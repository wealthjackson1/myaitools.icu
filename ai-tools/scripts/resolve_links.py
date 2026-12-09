#!/usr/bin/env python3
"""把第三方导航站 / 分销短链解析成工具官方地址。

线上数据里有一部分链接不是官网，而是两跳：
1. ``*.cgref.cn/<code>``  分销跳转链，302 到官网，落地页带 cg_click_id 等埋点；
2. ``ai-bot.cn/<slug>``   第三方 AI 导航站的详情页，正文里给出官网按钮
   （通常带 ``?utm_source=ai-bot.cn``）。

这些链接带着别人的归属码，不适合出现在公开仓库里，所以统一解析成官网地址，
结果写入 ``scripts/link_overrides.json``，构建时由 sanitize.py 套用。

用法::

    python scripts/resolve_links.py --src-json ../web/ai-tools.json
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import requests

CANDIDATE = re.compile(r"(cgref\.cn|cgaff\.link|ai-bot\.cn/)", re.I)
TRACKING_PARAMS = ("cg_click_id", "cgv", "utm", "utm_source", "utm_medium",
                   "utm_campaign", "utm_content", "utm_term", "sourceid")
OFFICIAL_IN_PAGE = re.compile(
    r'官网地址[^：:]{0,12}[：:]\s*(?:<[^>]*>\s*)*((?:https?://)[^\s<"\'）)]+)', re.I
)

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/122.0 Safari/537.36"}


def strip_tracking(url: str) -> str:
    parts = urlsplit(url)
    kept = [p for p in parts.query.split("&") if p and p.split("=")[0].lower() not in TRACKING_PARAMS]
    return urlunsplit((parts.scheme, parts.netloc, parts.path, "&".join(kept), ""))


def resolve(url: str) -> tuple[str, str | None]:
    try:
        resp = requests.get(url, headers=UA, timeout=20, allow_redirects=True)
    except requests.RequestException as exc:
        return url, f"请求失败 {exc.__class__.__name__}"

    final = resp.url
    if "ai-bot.cn" in urlsplit(final).netloc:
        # 详情页：正文里有「官网地址：https://…」一行
        match = OFFICIAL_IN_PAGE.search(resp.text)
        if not match:
            return url, "详情页未找到官网地址"
        official = match.group(1).rstrip("。，,;；")
        if "ai-bot.cn" in urlsplit(official).netloc:
            return url, "官网地址指向导航站自身"
        return strip_tracking(official), None

    return strip_tracking(final), None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src-json", required=True)
    ap.add_argument("--out", default="scripts/link_overrides.json")
    ap.add_argument("--workers", type=int, default=8)
    args = ap.parse_args()

    data = json.loads(Path(args.src_json).read_text(encoding="utf-8"))

    targets = []
    for tool in data.get("tools", []):
        url = tool.get("u", "")
        if CANDIDATE.search(url):
            targets.append(url)

    mapping, failed = {}, []
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        for url, (new, err) in zip(targets, pool.map(resolve, targets)):
            if err:
                failed.append((url, err))
            elif new != url:
                mapping[url] = new

    Path(args.out).write_text(
        json.dumps(mapping, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8"
    )
    print(f"resolved={len(mapping)} failed={len(failed)}")
    for url, err in failed:
        print(f"  ! {url}  {err}", file=sys.stderr)


if __name__ == "__main__":
    main()