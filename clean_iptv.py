#!/usr/bin/env python3
"""
每天定时拉取 vbskycn/iptv 直播源，并发测活，剔除失效线路，生成干净 m3u。
供车影 App 作为订阅源使用（格式保持 名称,URL + #genre# 分组，M3UParser 原生兼容）。

用法:
    python3 clean_iptv.py                      # 读默认上游，输出到默认路径
    python3 clean_iptv.py -i in.txt -o out.m3u # 指定输入输出
"""
import argparse
import concurrent.futures
import datetime
import re
import sys
import urllib.request
import urllib.error

UPSTREAM = "https://live.zbds.top/tv/iptv4.txt"   # vbskycn/iptv 的 IPv4 txt 源（自动更新）
TIMEOUT = 8          # 单条源探测超时（秒）
RANGE = "0-2048"     # 只探测开头 2KB，够判定 302/错误页/空流
WORKERS = 32         # 并发数


def fetch_text(url: str, timeout: int = 30) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read()
    return raw.decode("utf-8", errors="ignore")


def probe(url: str) -> bool:
    """探测单条源是否可用。返回 True 表示保留。"""
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0",
        "Range": f"bytes={RANGE}",
    })
    try:
        # 自定义 handler 禁止自动跟随重定向时，302 也能拿到 Location
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, req, fp, code, msg, headers, newurl):
                return None
        class HTTPSNoRedirect(urllib.request.HTTPSHandler):
            pass
        opener = urllib.request.build_opener(NoRedirect)
        try:
            resp = opener.open(req, timeout=TIMEOUT)
            code = resp.status
            body = resp.read(4096).decode("utf-8", errors="ignore").lower()
            final_url = resp.geturl()
        except urllib.error.HTTPError as he:
            code = he.code
            location = (he.headers.get("Location") or "").lower()
            # 跳转到 error_*.mp4 / 错误页 = 失效
            if code in (301, 302, 303, 307, 308):
                if "error" in location or "pirated" in location or "404" in location:
                    return False
                # 其它跳转：尝试跟随一次看最终是否可用
                if not location.startswith("http"):
                    return code in (200, 206)
                return probe(location)
            return code in (200, 206)
        if code not in (200, 206):
            return False
        # 返回一个错误页 mp4（内容里带 error/pirated 关键词）
        if ("error" in final_url or "pirated" in final_url):
            return False
        if "error" in body[:500] and ("pirated" in body or "not found" in body):
            return False
        return True
    except Exception:
        return False


def parse_lines(text: str):
    """逐行解析，返回 (行, 是否频道行, url)。"""
    out = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            out.append((raw, False, None))
            continue
        # 源站自带推广/更新时间行，不是频道，彻底丢弃（不写入输出）
        if re.search(r"(更新时间|izbds\.com|www\.izbds|支持作者)", line):
            continue
        if "#genre#" in line:
            out.append((raw, False, None))
            continue
        if line.startswith("#"):
            out.append((raw, False, None))
            continue
        # 找 url（取第一个 http 开头的位置）
        m = re.search(r"https?://[^\s,|]+", line)
        if m:
            out.append((raw, True, m.group(0)))
        else:
            out.append((raw, False, None))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-i", "--input", default=UPSTREAM)
    ap.add_argument("-o", "--output", default="clean_iptv.m3u")
    ap.add_argument("--min-keep", type=int, default=100,
                    help="可用频道低于此值时拒绝覆盖输出，避免源站抖动把好文件冲掉")
    args = ap.parse_args()

    print(f"[1/3] 拉取上游: {args.input}", flush=True)
    text = fetch_text(args.input)
    print(f"      原始 {len(text)} 字节", flush=True)

    rows = parse_lines(text)
    channel_rows = [(i, r, u) for i, (r, is_ch, u) in enumerate(rows) if is_ch]
    urls = [u for _, _, u in channel_rows]
    print(f"[2/3] 并发探测 {len(urls)} 条源（{WORKERS} 并发）...", flush=True)

    with concurrent.futures.ThreadPoolExecutor(max_workers=WORKERS) as ex:
        results = list(ex.map(probe, urls))

    keep = set(i for i, ok in zip([i for i, _, _ in channel_rows], results) if ok)
    drop_count = len(channel_rows) - len(keep)
    print(f"      可用 {len(keep)} / 失效 {drop_count}", flush=True)

    if len(keep) < args.min_keep:
        print(f"可用频道 {len(keep)} < 阈值 {args.min_keep}，判定上游异常，"
              f"拒绝覆盖 {args.output}", file=sys.stderr, flush=True)
        sys.exit(2)

    print(f"[3/3] 生成干净源: {args.output}", flush=True)
    kept_idx = set(i for i, _, _ in channel_rows if i in keep)
    out_lines = []
    for i, (raw, is_ch, _) in enumerate(rows):
        if not is_ch:
            out_lines.append(raw)
        elif i in kept_idx:
            out_lines.append(raw)
    stamp = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).strftime("%Y-%m-%d %H:%M:%S")
    header = (f"#EXTM3U\n# 自动过滤失效线路生成，来源 vbskycn/iptv\n"
              f"# 生成时间(北京时间): {stamp}  可用 {len(keep)}/{len(channel_rows)}\n")
    body = "\n".join(l for l in out_lines if l.strip())
    with open(args.output, "w", encoding="utf-8") as f:
        f.write(header + body + "\n")

    print(f"完成: {args.output} ({len(keep)} 个频道)", flush=True)


if __name__ == "__main__":
    main()
