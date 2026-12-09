#!/usr/bin/env python3
"""AI 工具库开源版构建脚本。

作用
----
把线上站点使用的 ``ai-tools.html`` 与 ``ai-tools.json`` 转成「可离线直接双击打开」
的静态包，同时把数据里的推广 / 邀请 / 渠道追踪参数清掉，保证公开仓库里不残留
任何带个人归属的链接或密钥。

用法
----
    python scripts/sanitize.py --src-web /path/to/site/web --out .

--src-web 指向主站 ``web/`` 目录（含 ai-tools.html、ai-tools.json、
ai-tools-diff.json、styles.css、shell.css、theme.css、theme.js）。
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

# ---------------------------------------------------------------------------
# 脱敏规则
# ---------------------------------------------------------------------------
# 纯推广 / 归属类参数，一律删除（大小写不敏感）
DROP_PARAMS = {
    "invitecode", "invite_code", "invite_ref", "invitationcode", "invitationtype",
    "inviterid", "icode", "usercode", "channelcode", "channel", "share_token",
    "share_code", "sharecode", "regfrom", "code", "sub_track", "dutoken",
    "third_id", "fr", "dist_source", "searchfr", "target", "huiwainvitecode",
    "aff", "affiliate", "ref", "referrer", "tracking_id",
    # 导航站 / 分销渠道常用的短参数
    "refer", "ref_id", "rel", "rmd", "hd", "ch", "ci", "adtag", "ytag", "ly",
    "pic", "fromid", "source_id", "shareruserid", "sqm", "hmsr", "utm_source",
    "sourcepage", "aid", "referrer_s", "full_name", "m", "c", "r", "s", "f", "q", "vd",
}

# 参数值本身就是「谁带来的」标记，命中即删
MARKER_VALUE = re.compile(
    r"(aibot|ai-bot|ai_bot|aigj|aitool|ai-tool|kfpt|bdqd|aigc)", re.I
)

# 值本身是推荐人的参数：只这类值才需要连带删除，避免误删正常业务参数
REFERRER_VALUE_PARAMS = {"from", "id", "type", "source"}

REFERRER_VALUE_HINTS = ("aigongjuji", "aibot", "dist", "register", "invite", "kfpt")

# 路径里夹带的邀请码 / 活动码：直接削到根或保留功能页
PATH_RULES = [
    (re.compile(r"/inviteCode/[^/]+/?$", re.I), "/"),
    (re.compile(r"/invite/[^/]+/?$", re.I), "/"),
    (re.compile(r"/invite/?$", re.I), "/"),
    (re.compile(r"/console/register-invite/[^/]+/?$", re.I), "/"),
    (re.compile(r"/hy_api/activity/invite/?$", re.I), "/"),
    (re.compile(r"/utms/[0-9a-f]{16,}/?$", re.I), "/"),
]

# 短链域名 / 特殊结构：显式改写（逐条人工确认过）
HOST_OVERRIDES = {
    "www.tokenpony.cn": ("https://www.tokenpony.cn/", None),
    "tokenpony.cn": ("https://tokenpony.cn/", None),
}

# 短链 / 活动短码：逐条确认真实落地页后写死（原链接都带归属码，不能直接暴露）
FULL_URL_OVERRIDES = {
    # 稿定：utms 活动链回到它最终落地的功能页
    "https://www.gaoding.com/utms/d0bf3af869c245eabb7f52bbcc85aa88": "https://www.gaoding.com/ai-product",
    "https://www.gaoding.com/utms/2a5760f7f0d74446b2c8ef68a34d5bfc": "https://www.gaoding.com/image",
    "https://www.gaoding.com/utms/dfdc2191877f434880bf01c62e86ea6c": "https://www.gaoding.com/koutu",
    "https://www.gaoding.com/utms/a98ffea27c9145089671bb8a06037423": "https://www.gaoding.com/image",
    "https://www.gaoding.com/utms/d44f184224104cd5a6705762888408ca": "https://www.gaoding.com/",
    "https://www.gaoding.com/utms/c2eb98df0bf24cd9a4b691b0e8d2914e": "https://www.gaoding.com/",
    "https://www.gaoding.art/utms/9f9e3162fb274b11810089a93ea547f1": "https://www.gaoding.art/",
    # 邀请活动页 / 分销短链：回到产品首页
    "https://huiyiai.net/hy_api/activity/invite?invite_code=594072316": "https://huiyiai.net/",
    "https://yizhi.iflyrec.com/?regFrom=XFTJ932&id=XFTJ932": "https://yizhi.iflyrec.com/",
    "https://www.chanjing.cc/refc?type=hzBuy&id=BEB41KJUj-n9rTc5kxR5WGKv6bdmvm_rv5Qpxs0XNFc": "https://www.chanjing.cc/",
    "https://artarchstudio.cgaff.link/s/3mnz8v5no1": "https://www.artarch.ai/create",
}

KEEP_PARAMS = {"keyword", "q", "search", "query", "lang"}

# 归因 / 埋点参数：前缀命中即删（utm_source、utm_plan、cg_click_id…）
DROP_PREFIXES = ("utm", "cg_", "cgv")

# 仍然是第三方导航站或分销跳转的域名，说明真官网没解析出来
THIRD_PARTY = re.compile(r"(cgref\.cn|cgaff\.link|ai-bot\.cn)", re.I)


def clean_url(url: str) -> tuple[str, bool]:
    """返回 (清洗后的 URL, 是否发生变化)。"""
    if not url or not url.lower().startswith(("http://", "https://")):
        return url, False

    if url in FULL_URL_OVERRIDES:
        return FULL_URL_OVERRIDES[url], True

    parts = urlsplit(url)
    host = parts.netloc.lower()

    override = HOST_OVERRIDES.get(host)
    if override and (override[1] is None or parts.path.startswith(override[1])):
        return override[0], True

    path = parts.path
    for pattern, repl in PATH_RULES:
        new_path = pattern.sub(repl, path)
        if new_path != path:
            path = new_path
            break

    kept = []
    for key, value in parse_qsl(parts.query, keep_blank_values=True):
        low = key.lower()
        if low in DROP_PARAMS:
            continue
        if low.startswith(DROP_PREFIXES):
            continue
        if MARKER_VALUE.search(value):
            continue
        if low in REFERRER_VALUE_PARAMS:
            # 这些参数名也可能是正常业务参数，只有值看起来是推荐人 / 注册活动时才删
            if any(h in value.lower() for h in REFERRER_VALUE_HINTS):
                continue
        kept.append((key, value))

    query = urlencode(kept, doseq=False)
    cleaned = urlunsplit((parts.scheme, parts.netloc, path, query, parts.fragment))
    if cleaned.endswith("?") or cleaned.endswith("/?"):
        cleaned = cleaned.rstrip("?")
    return cleaned, cleaned != url


def sanitize_payload(payload: dict, overrides: dict[str, str]) -> tuple[dict, dict]:
    """清洗工具数据，返回 (新数据, 报告)。"""
    changed: list[tuple[str, str, str]] = []
    dropped: list[str] = []

    def walk(node):
        if isinstance(node, dict):
            for key, value in list(node.items()):
                if key in ("u", "url") and isinstance(value, str):
                    target = overrides.get(value, value)
                    new, _ = clean_url(target)
                    if new != value:
                        changed.append((node.get("n", ""), value, new))
                        node[key] = new
                elif isinstance(value, (dict, list)):
                    walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(payload)

    # 仍然指向第三方导航站 / 分销短链的条目：真实官网无法确认，直接剔除
    tools = []
    for tool in payload.get("tools", []):
        if THIRD_PARTY.search(tool.get("u", "")):
            dropped.append(tool.get("n", ""))
            continue
        tools.append(tool)
    payload["tools"] = tools
    payload["total"] = len(tools)

    # 分类计数跟着重算，避免出现「标 70 实际 68」
    counter: dict[str, int] = {}
    for tool in tools:
        cid = tool.get("c", "")
        counter[cid] = counter.get(cid, 0) + 1
    for cat in payload.get("cats", []):
        if cat.get("id") in counter:
            cat["count"] = counter[cat["id"]]

    payload["source_note"] = (
        "站点目录基于公开信息整理并逐条改写，链接已去除邀请码、渠道码与推广参数，"
        "统一指向工具官方入口。"
    )
    report = {
        "tools": len(tools),
        "changed": changed,
        "dropped": dropped,
    }
    return payload, report


# ---------------------------------------------------------------------------
# HTML / 资源改写
# ---------------------------------------------------------------------------
HTML_RULES = [
    ("/static/styles.css", "assets/styles.css"),
    ("/static/shell.css", "assets/shell.css"),
    ("/static/theme.css", "assets/theme.css"),
    ("/static/theme.js", "assets/theme.js"),
    ("/static/ai-tools.json", "data/ai-tools.json"),
    ("/static/ai-tools-diff.json", "data/ai-tools-diff.json"),
    ('href="/painpoints"', 'href="https://myaitools.icu/painpoints" data-external="1"'),
    # 清洗后总量是 1488，文案里的 1500+ 对齐到实际区间
    ("1500+", "1400+"),
    (
        "数据加载失败，刷新一下试试。",
        "数据加载失败：直接双击打开（file://）时浏览器会拦截本地 JSON，"
        "请在本目录执行 python -m http.server 8000 后访问 http://localhost:8000/",
    ),
]

DROP_LINES = (
    'shell.js',  # 站点外壳：含登录、访客统计、内部导航接口，静态版不带
)

FONT_IMPORT = re.compile(r'@import\s+url\("https://fonts\.googleapis\.com[^"]*"\);\s*')


def build_html(src: Path, dst: Path) -> None:
    html = src.read_text(encoding="utf-8")
    for old, new in HTML_RULES:
        html = html.replace(old, new)
    html = "\n".join(
        line for line in html.splitlines() if not any(tag in line for tag in DROP_LINES)
    )
    html = html.replace(
        "<title>",
        "<!-- 开源版：纯静态，无后端依赖；数据见 data/ai-tools.json -->\n<title>",
        1,
    )
    dst.write_text(html + "\n", encoding="utf-8")


def build_css(src: Path, dst: Path) -> None:
    css = src.read_text(encoding="utf-8")
    css = FONT_IMPORT.sub("", css)  # 去掉 Google Fonts 外链，避免第三方请求
    dst.write_text(css, encoding="utf-8")


def build_theme_js(src: Path, dst: Path) -> None:
    js = src.read_text(encoding="utf-8")
    # 静态版没有后端 /api/site，删掉该请求，只保留本地主题记忆
    js = re.sub(
        r'fetch\("/api/site".*?\.catch\(function \(\) \{\}\);\n',
        "",
        js,
        flags=re.S,
    )
    dst.write_text(js, encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src-web", required=True)
    ap.add_argument("--out", default=".")
    args = ap.parse_args()

    src = Path(args.src_web)
    out = Path(args.out)
    (out / "assets").mkdir(parents=True, exist_ok=True)
    (out / "data").mkdir(parents=True, exist_ok=True)

    build_html(src / "ai-tools.html", out / "index.html")
    for name in ("styles.css", "shell.css", "theme.css"):
        build_css(src / name, out / "assets" / name)
    build_theme_js(src / "theme.js", out / "assets" / "theme.js")

    payload = json.loads((src / "ai-tools.json").read_text(encoding="utf-8"))
    overrides_path = Path(__file__).with_name("link_overrides.json")
    overrides = (
        json.loads(overrides_path.read_text(encoding="utf-8"))
        if overrides_path.exists()
        else {}
    )
    payload, report = sanitize_payload(payload, overrides)
    (out / "data" / "ai-tools.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    shutil.copyfile(src / "ai-tools-diff.json", out / "data" / "ai-tools-diff.json")

    print(
        f"tools={report['tools']}  urls_cleaned={len(report['changed'])}  "
        f"dropped={len(report['dropped'])}"
    )
    for name, old, new in report["changed"]:
        print(f"- {name}\n    {old}\n -> {new}")
    if report["dropped"]:
        print("剔除（真官网无法确认）：" + "、".join(report["dropped"]))


if __name__ == "__main__":
    main()
