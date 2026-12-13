#!/usr/bin/env python3
"""
每天定时拉取 vbskycn/iptv 直播源，并发测真实 TTFB，剔除失效与慢线路，
同一频道多线路按延迟升序排列（最快的排最前，App 默认取第一条），
生成"又快又干净"的 m3u 供车影 App 订阅。格式保持 名称,URL + #genre# 分组（M3UParser 原生兼容）。

用法:
    python3 clean_iptv.py                              # 读默认上游，输出到默认路径
    python3 clean_iptv.py -i in.txt -o out.m3u         # 指定输入输出
    python3 clean_iptv.py --max-latency 300            # 只保留 TTFB<=300ms 的线路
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

UPSTREAM = "https://live.zbds.top/tv/iptv4.txt"   # vbskycn/iptv 的 IPv4 txt 源（自动更新）
TIMEOUT = 8          # 单条源探测超时（秒）
RANGE = "0-2048"     # 只探测开头 2KB，够判定 302/错误页/空流
WORKERS = 48         # 并发数（测 TTFB 很快，比旧版 32 略高）

UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """禁止自动跟随重定向，302 也能拿到 Location 自行判定。"""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def fetch_text(url: str, timeout: int = 30) -> str:
    # 本地路径直接读（方便离线测试），否则走网络
    if not re.match(r"^https?://", url, re.I):
        with open(url, "rb") as f:
            raw = f.read()
        return raw.decode("utf-8", errors="ignore")
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read()
    return raw.decode("utf-8", errors="ignore")


def probe(url: str):
    """探测单条源。返回 (可用: bool, ttfb_ms: int)。
    ttfb = 从发请求到收到响应头的时间（收到头即记，不下载 body），
    与 App 端 ChannelLatencyService 的 TTFB 口径一致。失败返回 (False, -1)。"""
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
            # 302 等跳转：跳转错误页/盗版提示 = 失效；其它Location视为可用（记到头的耗时）
            if code in (301, 302, 303, 307, 308):
                if any(k in location for k in ("error", "pirated", "404", "notfound")):
                    return False, -1
                ttfb_ms = int((time.monotonic() - started) * 1000)
                return (True, max(ttfb_ms, 1)) if location else (False, -1)
            return False, -1
        if code not in (200, 206):
            return False, -1
        # 网页源（text/html）：播放器当视频流播不了，跟 App 的 webPagePenalty 一致，直接剔除
        if "html" in ctype:
            return False, -1
        # 返回 error 页 mp4 / 盗版提示
        if any(k in final_url for k in ("error", "pirated")):
            return False, -1
        if "error" in body[:300] and ("pirated" in body or "not found" in body):
            return False, -1
        return True, max(ttfb_ms, 1)
    except Exception:
        return False, -1


def parse_lines(text: str):
    """逐行解析，返回 (原始行, 是否频道行, 频道名, url)。"""
    out = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        # 源站自带推广/更新时间行，彻底丢弃（不写入输出）
        if re.search(r"(更新时间|izbds\.com|www\.izbds|支持作者)", line):
            continue
        if "#genre#" in line or line.startswith("#"):
            out.append((raw, False, None, None))
            continue
        # 频道行格式：名称,URL
        if "," in line:
            name, url = line.split(",", 1)
            m = re.search(r"https?://[^\s,|]+", url)
            if m and name.strip():
                out.append((raw, True, name.strip(), m.group(0)))
                continue
        m = re.search(r"https?://[^\s,|]+", line)
        if m:
            out.append((raw, True, line.split(",")[0].strip(), m.group(0)))
        else:
            out.append((raw, False, None, None))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-i", "--input", default=UPSTREAM)
    ap.add_argument("-o", "--output", default="clean_iptv.m3u")
    ap.add_argument("--max-latency", type=int, default=1500,
                    help="只保留 TTFB<=该毫秒值的线路；0=不按延迟过滤仅排序 (默认 1500，太严会误删过多频道)")
    ap.add_argument("--min-keep", type=int, default=100,
                    help="可用频道低于此值时拒绝覆盖输出，避免源站抖动把好文件冲掉")
    args = ap.parse_args()

    print(f"[1/4] 拉取上游: {args.input}", flush=True)
    text = fetch_text(args.input)
    print(f"      原始 {len(text)} 字节", flush=True)

    rows = parse_lines(text)
    ch_idx = [i for i, (_, is_ch, _, _) in enumerate(rows) if is_ch]
    urls = [rows[i][3] for i in ch_idx]
    print(f"[2/4] 并发探测 {len(urls)} 条线路的 TTFB（{WORKERS} 并发）...", flush=True)

    with concurrent.futures.ThreadPoolExecutor(max_workers=WORKERS) as ex:
        results = list(ex.map(probe, urls))

    # 每条线路的探测结果：idx -> ttfb（仅可用）
    ttfb = {}
    alive = 0
    for i, (ok, ms) in zip(ch_idx, results):
        if ok:
            alive += 1
            ttfb[i] = ms
    print(f"      存活 {alive}/{len(urls)}", flush=True)

    # 按频道名分组，把同频道的线路按 TTFB 升序重排；过滤超阈值、剔除全灭频道
    groups = {}   # 频道名 -> [(行索引, ttfb), ...]
    name_order = []
    for i in ch_idx:
        name = rows[i][2]
        if name not in groups:
            groups[name] = []
            name_order.append(name)
        if i in ttfb and (args.max_latency <= 0 or ttfb[i] <= args.max_latency):
            groups[name].append((i, ttfb[i]))

    kept = {}
    for name, items in groups.items():
        if not items:
            continue                      # 该频道所有线路都失效/超阈值 → 整个丢弃
        # 同一 URL 去重（保留 TTFB 最小的那条），避免重复线路刷屏
        dedup = {}
        for i, ms in items:
            url = rows[i][3]
            if url not in dedup or ms < dedup[url][1]:
                dedup[url] = (i, ms)
        items = sorted(dedup.values(), key=lambda x: x[1])   # TTFB 升序：最快线路排最前
        kept[name] = [i for i, _ in items]
    total_kept = sum(len(v) for v in kept.values())
    print(f"[3/4] 延迟过滤(<= {args.max_latency or '不限'}ms)后保留 {total_kept} 条线路 / {len(kept)} 个频道", flush=True)

    all_ms = [ms for items in groups.values() for _, ms in items]
    if all_ms:
        all_ms.sort()
        p50 = all_ms[len(all_ms) // 2]
        p90 = all_ms[int(len(all_ms) * 0.9)]
        print(f"      TTFB 分布: 最快 {all_ms[0]}ms / 中位 {p50}ms / P90 {p90}ms / 最慢 {all_ms[-1]}ms", flush=True)

    if len(kept) < args.min_keep:
        print(f"可用频道 {len(kept)} < 阈值 {args.min_keep}，判定上游异常，"
              f"拒绝覆盖 {args.output}", file=sys.stderr, flush=True)
        sys.exit(2)

    # 重建输出：分组行保留；频道行按新顺序（同频道最快在前）写出
    print(f"[4/4] 生成干净源: {args.output}", flush=True)
    out_lines = []
    emitted_names = set()
    for i, (raw, is_ch, name, _) in enumerate(rows):
        if not is_ch:
            out_lines.append(raw)
            continue
        # 每个频道名只写一次：首次遇到时按 TTFB 升序写出该频道所有可用线路，
        # 之后再遇到同名行直接跳过（上游常有同名重复行，不能重复写整组）。
        if name in emitted_names:
            continue
        if name in kept:
            for j in kept[name]:             # 按 TTFB 升序写出该频道所有可用线路
                out_lines.append(rows[j][0])
            emitted_names.add(name)
    stamp = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).strftime("%Y-%m-%d %H:%M:%S")
    header = (f"#EXTM3U\n# 自动测 TTFB 过滤慢/失效线路生成，来源 vbskycn/iptv\n"
              f"# 生成时间(北京时间): {stamp}  频道 {len(kept)}  线路 {total_kept}  "
              f"延迟阈值 {args.max_latency or '不限'}ms  同频道按延迟升序(最快在前)\n")
    body = "\n".join(l for l in out_lines if l.strip())
    with open(args.output, "w", encoding="utf-8") as f:
        f.write(header + body + "\n")

    print(f"完成: {args.output} ({len(kept)} 频道 / {total_kept} 线路)", flush=True)


if __name__ == "__main__":
    main()
