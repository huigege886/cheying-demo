#!/usr/bin/env python3
"""
每天定时拉取国内直播源，只保留【央视/卫视/地方】国内台，
并发探测剔除失效线路；不按延迟过滤、不按延迟排序，线路保持源里的原始先后顺序；
输出按「央视频道 -> 卫视频道 -> 地方频道」分组，组内央视按频道号、其余按名称排序。
格式为标准 M3U（#EXTINF + group-title 分组），任何 M3U 解析器均可直接解析。

用法:
    python3 clean_iptv.py                              # 读默认上游，输出到默认路径
    python3 clean_iptv.py -i in.m3u -o out.m3u         # 指定输入（可逗号分隔多个）
    python3 clean_iptv.py --max-latency 100            # 可选：额外只留 TTFB<=该毫秒值的线路（默认 0=不按延迟过滤）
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

UPSTREAMS = [
    "https://iptv.445569.xyz/live.m3u",
    "https://raw.githubusercontent.com/vbskycn/iptv/master/tv/iptv4.m3u",
]
# 只保留这三类国内台，其余（体育/影视/动漫/港澳台/外语等）一律丢弃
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
    """统一央视命名：CCTV-1/CCTV1综合/CCTV1港澳版 -> CCTV1。"""
    name = name.strip()
    if re.match(r"^CCTV", name, re.I) or group == "央视频道":
        m = re.match(r"^CCTV\s*[-—\u2013]?\s*(\d+)\s*(\+?)", name, re.I)
        if m:
            return f"CCTV{m.group(1)}{m.group(2)}"
    return name


def classify(name: str, group: str):
    """归一到三国内分组；非国内台返回 None。"""
    if "央卫视频道" in group:                       # 🇨🇳央卫视频道❶❷❸
        if re.match(r"^CETV", name, re.I):
            return None                              # 中国教育台 CETV 剔除
        if re.match(r"^(CCTV|CGTN)", name, re.I):
            return "央视频道"
        if "卫视" in name:
            return "卫视频道"
        return None                                  # 其余专业/购物频道丢弃
    if re.match(r"🇨🇳(.+)频道", group):              # 🇨🇳四川频道 / 🇨🇳广东频道 ...
        return "地方频道"
    if "央视频道" in group:
        return "央视频道"
    if "卫视频道" in group:
        return "卫视频道"
    if "地方频道" in group:
        return "地方频道"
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
                    help="输入源，多个用英文逗号分隔；不填用内置上游")
    ap.add_argument("-o", "--output", default="clean_iptv.m3u")
    ap.add_argument("--max-latency", type=int, default=0,
                    help="可选：只保留 TTFB<=该毫秒值的线路；0=不按延迟过滤（默认 0）")
    ap.add_argument("--min-keep", type=int, default=100,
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

    # URL 去重（同一 URL 只探测一次，保序）
    seen = set()
    uniq = []
    for name, url, grp in all_recs:
        if url in seen:
            continue
        seen.add(url)
        uniq.append((name, url, grp))
    print(f"[2/5] 合并去重后 {len(uniq)} 条线路，并发探测存活（{WORKERS} 并发）...", flush=True)

    with concurrent.futures.ThreadPoolExecutor(max_workers=WORKERS) as ex:
        results = list(ex.map(lambda r: probe(r[1]), uniq))

    alive = sum(1 for ok, _ in results if ok)
    print(f"      存活 {alive}/{len(uniq)}", flush=True)

    # 按 (分组, 频道名) 聚合；剔除失效、可选延迟过滤；线路保持源原始顺序（不按 TTFB 排序）
    groups = defaultdict(list)   # (group,name) -> [(url,ms),...]  按遍历顺序即源顺序
    all_ms = []
    for (name, url, grp), (ok, ms) in zip(uniq, results):
        if not ok:
            continue
        if args.max_latency > 0 and ms > args.max_latency:
            continue
        groups[(grp, name)].append((url, ms))
        all_ms.append(ms)

    # 频道内 URL 去重，保持源顺序（不排序）
    kept = {}
    for key, items in groups.items():
        seen_url = set()
        ordered = []
        for url, ms in items:
            if url in seen_url:
                continue
            seen_url.add(url)
            ordered.append((url, ms))
        kept[key] = ordered
    total_kept = sum(len(v) for v in kept.values())

    limit_txt = f"<= {args.max_latency}ms" if args.max_latency > 0 else "不限(已剔失效)"
    print(f"[3/5] 过滤({limit_txt})后保留 {total_kept} 条线路 / {len(kept)} 个频道", flush=True)
    if all_ms:
        all_ms.sort()
        p50 = all_ms[len(all_ms) // 2]
        print(f"      TTFB 参考: 最快 {all_ms[0]}ms / 中位 {p50}ms / 最慢 {all_ms[-1]}ms（仅统计，不用于排序）", flush=True)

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
        for key in keys:
            name = key[1]
            for url, _ in kept[key]:
                # 标准 M3U：#EXTINF 行携带分组属性，正文为纯 URL，任何 M3U 解析器都能吃。
                out_lines.append(f'#EXTINF:-1 tvg-id="{name}" group-title="{grp}",{name}')
                out_lines.append(url)

    stamp = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).strftime("%Y-%m-%d %H:%M:%S")
    header = (
        f"#EXTM3U\n"
        f"# 每日自动剔除失效线路生成，仅保留央视/卫视/地方国内台，多上游合并自动清洗\n"
        f"# 生成时间(北京时间): {stamp}  频道 {len(kept)}  线路 {total_kept}  "
        f"延迟 {limit_txt}  线路保持源顺序\n"
    )
    with open(args.output, "w", encoding="utf-8") as f:
        f.write(header + "\n".join(l for l in out_lines if l.strip()) + "\n")

    print(f"[5/5] 完成: {args.output} ({len(kept)} 频道 / {total_kept} 线路)", flush=True)


if __name__ == "__main__":
    main()
