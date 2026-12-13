#!/usr/bin/env python3
"""
每天定时拉取多个公开直播源，合并后只保留【央视/卫视/地方】国内台，
并发测真实 TTFB，剔除失效与慢线路，只留 <=100ms 的线路；
同一频道多线路按延迟升序（最快的排最前，App 默认取第一条）；
输出按「央视频道 -> 卫视频道 -> 地方频道」分组，组内央视按频道号、其余按名称排序。
格式保持 名称,URL + #genre# 分组（车影 App / M3UParser 原生兼容）。

用法:
    python3 clean_iptv.py                              # 读默认上游，输出到默认路径
    python3 clean_iptv.py -i in.txt -o out.m3u         # 指定输入（可逗号分隔多个）
    python3 clean_iptv.py --max-latency 100            # 只保留 TTFB<=该毫秒值的线路（默认 100）
    python3 clean_iptv.py --max-latency 0              # 不按延迟过滤，仅按存活+排序
"""
import argparse
import concurrent.futures
import datetime
import re
import sys
import time
import urllib.request
import urllib.error
from collections import defaultdict

# 多源合并：best-fan 覆盖全且有低延迟央视公网线路；vbskycn 补地方台
UPSTREAMS = [
    "https://raw.githubusercontent.com/best-fan/iptv-sources/main/cn_all.m3u8",
    "https://live.zbds.top/tv/iptv4.txt",
]
# 只保留这三类国内台，其余（电影/数字/儿童/纪录/解说/音乐/春晚等）一律丢弃
KEEP_GROUPS = ("央视频道", "卫视频道", "地方频道")
GROUP_RANK = {g: i for i, g in enumerate(KEEP_GROUPS)}

TIMEOUT = 8          # 单条源探测超时（秒）
RANGE = "0-2048"     # 只探测开头 2KB，够判定 302/错误页/空流
WORKERS = 64         # 并发数

UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """禁止自动跟随重定向，302 也能拿到 Location 自行判定。"""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def fetch_text(url: str, timeout: int = 30) -> str:
    if not re.match(r"^https?://", url, re.I):
        with open(url, "rb") as f:
            raw = f.read()
        return raw.decode("utf-8", errors="ignore")
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read()
    return raw.decode("utf-8", errors="ignore")


def probe(url: str):
    """探测单条源，返回 (可用: bool, ttfb_ms: int)。TTFB = 发请求到收到响应头的时间。"""
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Range": f"bytes={RANGE}"})
    opener = urllib.request.build_opener(NoRedirect)
    started = time.monotonic()
    try:
        try:
            resp = opener.open(req, timeout=TIMEOUT)
            ttfb_ms = int((time.monotonic() - started) * 1000)
            code = resp.status
            ctype = (resp.headers.get("Content-Type") or "").lower()
            body = resp.read(512).decode("utf-8", errors="ignore").lower()
            final_url = resp.geturl().lower()
        except urllib.error.HTTPError as he:
            code = he.code
            ctype = (he.headers.get("Content-Type") or "").lower()
            location = (he.headers.get("Location") or "").lower()
            final_url = location
            body = ""
            if code in (301, 302, 303, 307, 308):
                if any(k in location for k in ("error", "pirated", "404", "notfound")):
                    return False, -1
                ttfb_ms = int((time.monotonic() - started) * 1000)
                return (True, max(ttfb_ms, 1)) if location else (False, -1)
            return False, -1
        if code not in (200, 206):
            return False, -1
        if "html" in ctype:
            return False, -1
        if any(k in final_url for k in ("error", "pirated")):
            return False, -1
        if "error" in body[:300] and ("pirated" in body or "not found" in body):
            return False, -1
        return True, max(ttfb_ms, 1)
    except Exception:
        return False, -1


def parse_extinf(text: str):
    """解析标准 M3U：#EXTINF:...group-title="X"...,名称  下一行 URL。"""
    recs = []
    cur_name = cur_group = None
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("#EXTINF"):
            m = re.search(r",([^,]+)\s*$", line)
            cur_name = m.group(1).strip() if m else None
            g = re.search(r'group-title="([^"]*)"', line)
            cur_group = g.group(1).strip() if g else None
        elif line.startswith("http") and cur_name:
            m = re.search(r"https?://[^\s,|]+", line)
            if m:
                recs.append((cur_name, m.group(0), cur_group or ""))
            cur_name = cur_group = None
    return recs


def parse_genre(text: str):
    """解析 名称,URL + #genre# 分组 格式。"""
    recs = []
    cur = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if re.search(r"(更新时间|izbds\.com|www\.izbds|支持作者)", line):
            continue
        if "#genre#" in line:
            cur = line.split(",")[0].strip()
            continue
        if "," in line:
            name, url = line.split(",", 1)
            m = re.search(r"https?://[^\s,|]+", url)
            if m and name.strip():
                recs.append((name.strip(), m.group(0), cur or ""))
    return recs


def normalize_name(name: str, group: str) -> str:
    """统一央视命名：CCTV-1/CCTV1/CCTV-1综合 -> CCTV1；CCTV-5+ -> CCTV5+。"""
    name = name.strip()
    if re.match(r"^CCTV", name, re.I) or group == "央视频道":
        m = re.match(r"^CCTV\s*[-—\u2013]?\s*(\d+)\s*(\+?)", name, re.I)
        if m:
            return f"CCTV{m.group(1)}{m.group(2)}"
    return name


def classify(name: str, group: str):
    """归一到三国内分组；非国内台返回 None。"""
    if group in KEEP_GROUPS:
        return group
    if re.match(r"^CCTV", name, re.I):
        return "央视频道"
    if "卫视" in name:
        return "卫视频道"
    return None


def sort_key(item):
    """央视按频道号，其余按名称；组顺序 央视->卫视->地方。"""
    (group, name) = item
    if group == "央视频道":
        m = re.search(r"(\d+)", name)
        sub = (0, int(m.group(1)), name) if m else (1, 0, name)
        return (GROUP_RANK.get(group, 99),) + sub
    return (GROUP_RANK.get(group, 99), 0, name)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-i", "--input", default=None,
                    help="输入源，多个用英文逗号分隔；不填用内置多源列表")
    ap.add_argument("-o", "--output", default="clean_iptv.m3u")
    ap.add_argument("--max-latency", type=int, default=100,
                    help="只保留 TTFB<=该毫秒值的线路；0=不按延迟过滤仅排序 (默认 100)")
    ap.add_argument("--min-keep", type=int, default=60,
                    help="可用频道低于此值时拒绝覆盖输出，避免源站抖动把好文件冲掉")
    args = ap.parse_args()

    sources = args.input.split(",") if args.input else UPSTREAMS
    print(f"[1/5] 拉取 {len(sources)} 个上游源...", flush=True)
    all_recs = []
    for src in sources:
        try:
            text = fetch_text(src.strip())
        except Exception as e:
            print(f"      跳过 {src}: {e}", flush=True)
            continue
        recs = parse_extinf(text) if "#EXTINF" in text[:2000] else parse_genre(text)
        kept = [(normalize_name(n, g), u, classify(normalize_name(n, g), g)) for n, u, g in recs]
        kept = [r for r in kept if r[2]]     # 只留国内三组
        print(f"      {src}: {len(recs)} 条 -> 国内台 {len(kept)} 条", flush=True)
        all_recs.extend(kept)

    # URL 去重（同一 URL 只探测一次）
    seen = set()
    uniq = []
    for name, url, grp in all_recs:
        if url in seen:
            continue
        seen.add(url)
        uniq.append((name, url, grp))
    print(f"[2/5] 合并去重后 {len(uniq)} 条线路，并发探测 TTFB（{WORKERS} 并发）...", flush=True)

    with concurrent.futures.ThreadPoolExecutor(max_workers=WORKERS) as ex:
        results = list(ex.map(lambda r: probe(r[1]), uniq))

    alive = sum(1 for ok, _ in results if ok)
    print(f"      存活 {alive}/{len(uniq)}", flush=True)

    # 按 (分组, 频道名) 聚合，过滤超阈值，URL 去重，TTFB 升序
    groups = defaultdict(list)   # (group,name) -> [(url,ms),...]
    all_ms = []
    for (name, url, grp), (ok, ms) in zip(uniq, results):
        if not ok:
            continue
        if args.max_latency > 0 and ms > args.max_latency:
            continue
        groups[(grp, name)].append((url, ms))
        all_ms.append(ms)

    # 每个频道内 URL 去重 + 按 TTFB 升序
    kept = {}
    for key, items in groups.items():
        dedup = {}
        for url, ms in items:
            if url not in dedup or ms < dedup[url]:
                dedup[url] = ms
        kept[key] = sorted(dedup.items(), key=lambda x: x[1])
    total_kept = sum(len(v) for v in kept.values())

    limit_txt = f"<= {args.max_latency}ms" if args.max_latency > 0 else "不限"
    print(f"[3/5] 延迟过滤({limit_txt})后保留 {total_kept} 条线路 / {len(kept)} 个频道", flush=True)
    if all_ms:
        all_ms.sort()
        p50 = all_ms[len(all_ms) // 2]
        p90 = all_ms[int(len(all_ms) * 0.9)]
        print(f"      TTFB 分布: 最快 {all_ms[0]}ms / 中位 {p50}ms / P90 {p90}ms / 最慢 {all_ms[-1]}ms", flush=True)

    # 按组统计
    by_grp = defaultdict(int)
    for (grp, name) in kept:
        by_grp[grp] += 1
    for grp in KEEP_GROUPS:
        print(f"      {grp}: {by_grp[grp]} 个频道", flush=True)

    if len(kept) < args.min_keep:
        print(f"可用频道 {len(kept)} < 阈值 {args.min_keep}，判定上游异常，"
              f"拒绝覆盖 {args.output}", file=sys.stderr, flush=True)
        sys.exit(2)

    print(f"[4/5] 分组排序写出: {args.output}", flush=True)
    out_lines = []
    for grp in KEEP_GROUPS:
        keys = sorted([k for k in kept if k[0] == grp], key=sort_key)
        if not keys:
            continue
        out_lines.append(f"{grp},#genre#")
        for key in keys:
            name = key[1]
            for url, _ in kept[key]:
                out_lines.append(f"{name},{url}")

    stamp = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).strftime("%Y-%m-%d %H:%M:%S")
    header = (
        f"#EXTM3U\n"
        f"# 每日自动测 TTFB 过滤生成，仅保留央视/卫视/地方国内台，来源 best-fan/iptv-sources + vbskycn/iptv\n"
        f"# 生成时间(北京时间): {stamp}  频道 {len(kept)}  线路 {total_kept}  "
        f"延迟阈值 {limit_txt}  同频道按延迟升序(最快在前)\n"
    )
    with open(args.output, "w", encoding="utf-8") as f:
        f.write(header + "\n".join(l for l in out_lines if l.strip()) + "\n")

    print(f"[5/5] 完成: {args.output} ({len(kept)} 频道 / {total_kept} 线路)", flush=True)


if __name__ == "__main__":
    main()
