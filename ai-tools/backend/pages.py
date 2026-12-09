"""服务端渲染层：工具详情页、分类页、sitemap 与 llms.txt。

为什么需要它
------------
前台是纯 JS 渲染，爬虫和 AI 助手抓不到 1500+ 条工具。这里为每条工具、每个分类
生成一个真实可索引的 HTML 页面（含 canonical、OG、JSON-LD 面包屑），并把它们
写进 sitemap.xml —— 页面数量与内链结构是这套工具库最主要的自然流量来源。

站点名与域名走环境变量，不与具体站点绑定：
    AITOOLS_SITE=https://example.com
    AITOOLS_SITE_NAME=AI精品
"""
from __future__ import annotations

import hashlib
import html as _html
import json as _json
import os
import re
import time
from pathlib import Path
from urllib.parse import quote

SITE = os.environ.get("AITOOLS_SITE", "https://myaitools.icu").rstrip("/")
SITE_NAME = os.environ.get("AITOOLS_SITE_NAME", "AI精品")
LANG = "zh-CN"

_CACHE: dict = {"mtime": 0.0, "data": None, "index": None}
_SITEMAP: dict = {"at": 0.0, "xml": ""}


def _esc(s) -> str:
    return _html.escape(str(s if s is not None else ""), quote=True)


def load_tools(data_dir: Path) -> dict:
    p = Path(data_dir) / "ai-tools.json"
    try:
        mtime = p.stat().st_mtime
    except OSError:
        return {"cats": [], "tools": [], "total": 0, "updated": ""}
    if _CACHE["data"] is None or _CACHE["mtime"] != mtime:
        try:
            data = _json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            return {"cats": [], "tools": [], "total": 0, "updated": ""}
        index = {_slug(t): t for t in (data.get("tools") or [])}
        _CACHE.update({"mtime": mtime, "data": data, "index": index})
    return _CACHE["data"]


def tool_slug(name: str, url: str) -> str:
    """稳定、唯一的详情页 slug：名称 ascii 化 + 官网 URL 短哈希。"""
    base = re.sub(r"[^a-z0-9]+", "-", str(name).lower()).strip("-")[:42] or "ai-tool"
    digest = hashlib.md5(str(url).encode("utf-8")).hexdigest()[:8]
    return f"{base}-{digest}"


def _slug(t: dict) -> str:
    """优先用数据里固化的 slug（基于清洗前 URL），保证旧链接不失效。"""
    return str(t.get("slug") or tool_slug(t.get("n", ""), t.get("u", "")))


def _cat_map(data: dict) -> dict:
    return {str(c.get("id")): c for c in (data.get("cats") or [])}


def _page_shell(title: str, desc: str, body_html: str, jsonld: dict, canonical: str) -> str:
    ld = _json.dumps(jsonld, ensure_ascii=False).replace("</", "<\\/")
    return f"""<!DOCTYPE html>
<html lang="{LANG}">
<head data-seo="1">
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>{_esc(title)}</title>
<meta name="description" content="{_esc(desc)}" />
<meta name="robots" content="index,follow,max-image-preview:large" />
<link rel="canonical" href="{_esc(SITE + canonical)}" />
<meta property="og:type" content="website" />
<meta property="og:site_name" content="{_esc(SITE_NAME)}" />
<meta property="og:locale" content="zh_CN" />
<meta property="og:title" content="{_esc(title)}" />
<meta property="og:description" content="{_esc(desc)}" />
<meta property="og:url" content="{_esc(SITE + canonical)}" />
<meta name="twitter:card" content="summary" />
<script type="application/ld+json">{ld}</script>
<style>
*{{box-sizing:border-box}}body{{margin:0;background:#070a0f;color:#e9eff8;font:14px/1.7 -apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif}}
a{{color:#5eead4;text-decoration:none}}a:hover{{text-decoration:underline}}.wrap{{max-width:900px;margin:0 auto;padding:22px 20px 70px}}
.top{{display:flex;gap:16px;flex-wrap:wrap;align-items:center;border-bottom:1px solid #1d2836;padding-bottom:14px}}
.top b{{font-size:17px}}.top a{{font-size:12px;color:#8fa3ba}}.crumb{{color:#6b7d92;font-size:12px;margin:18px 0}}
h1{{font-size:26px;margin:0 0 8px}}h2{{font-size:16px;margin:28px 0 10px;color:#5eead4}}.desc{{color:#9bb0c9;font-size:14px;max-width:72ch}}
.card{{background:#0e131c;border:1px solid #1d2836;border-radius:14px;padding:18px 20px;margin-top:16px}}
.tags{{display:flex;gap:8px;flex-wrap:wrap;margin:12px 0}}.tag{{border:1px solid #26384a;border-radius:999px;padding:3px 10px;font-size:11px;color:#9bb0c9}}
.btn{{display:inline-block;background:linear-gradient(135deg,#0e7490,#4f46e5);color:#fff!important;border-radius:10px;padding:10px 20px;font-weight:700;margin-top:6px}}
ul.grid{{list-style:none;padding:0;margin:0;display:grid;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));gap:9px}}
ul.grid li{{background:#0e131c;border:1px solid #1d2836;border-radius:9px;padding:9px 12px;font-size:12.5px}}
small{{color:#6b7d92}}
</style>
</head>
<body>
<div class="wrap">
<div class="top"><b>✦ {_esc(SITE_NAME)}</b><a href="/">AI 工具库</a></div>
{body_html}
</div>
</body>
</html>"""


def tool_page(data_dir: Path, slug: str) -> str | None:
    data = load_tools(data_dir)
    t = (_CACHE.get("index") or {}).get(slug)
    if not t:
        return None
    cats = _cat_map(data)
    cid = str(t.get("c") or "")
    cat = cats.get(cid, {})
    cat_name = str(cat.get("name") or cid or "AI 工具")
    name = str(t.get("n") or "")
    desc = str(t.get("d") or f"{name} 是什么？怎么用？本页汇总工具用途、官方入口与同类替代。")
    reason = str(t.get("r") or "")
    tags = [str(x) for x in (t.get("g") or [])]
    if t.get("pk"):
        tags.append("主编精选")
    official = str(t.get("u") or "")
    title = f"{name} · {cat_name} AI 工具怎么用 | {SITE_NAME}"
    meta_desc = (desc + ("；" + reason if reason else "") + f"。查看 {name} 的官方入口与同类工具。")[:180]
    related = [x for x in (data.get("tools") or []) if str(x.get("c")) == cid and x is not t][:12]
    body = [
        '<div class="crumb"><a href="/">首页</a> / <a href="/tools/' + _esc(cid) + '">' + _esc(cat_name) + '</a> / ' + _esc(name) + '</div>',
        f'<h1>{_esc(name)}</h1>',
        f'<p class="desc">{_esc(desc)}</p>',
        '<div class="tags">' + "".join(f'<span class="tag">{_esc(x)}</span>' for x in tags) + '</div>',
        f'<div class="card">{("<b>为什么收录：</b>" + _esc(reason)) if reason else ""}'
        f'<p><small>分类：{_esc(cat_name)} · 数据更新于 {_esc(data.get("updated",""))}</small></p>'
        + (f'<a class="btn" href="{_esc(official)}" target="_blank" rel="noopener noreferrer">前往 {_esc(name)} 官网 →</a>' if official else "")
        + '</div>',
        f'<h2>{_esc(name)} 的常见用途</h2><div class="card"><p class="desc">'
        + _esc(desc) + (" " + _esc(reason) if reason else "")
        + '</p><p><small>本页信息来自公开收录，官方功能与价格以官网为准。</small></p></div>',
        f'<h2>同类 {_esc(cat_name)} 工具</h2><ul class="grid">',
    ]
    for x in related:
        body.append(f'<li><a href="/tool/{_esc(_slug(x))}">{_esc(str(x.get("n") or ""))}</a></li>')
    body.append('</ul><p style="margin-top:26px"><a href="/">← 返回全部 AI 工具</a></p>')
    ld = {
        "@context": "https://schema.org", "@graph": [
            {"@type": "SoftwareApplication", "name": name, "description": desc,
             "applicationCategory": cat_name, "operatingSystem": "Web",
             "url": official or SITE + "/tool/" + slug, "inLanguage": LANG,
             "isPartOf": {"@id": SITE + "#website"}},
            {"@type": "BreadcrumbList", "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": SITE_NAME, "item": SITE + "/"},
                {"@type": "ListItem", "position": 2, "name": cat_name, "item": SITE + "/tools/" + quote(cid)},
                {"@type": "ListItem", "position": 3, "name": name, "item": SITE + "/tool/" + slug},
            ]},
        ],
    }
    return _page_shell(title, meta_desc, "\n".join(body), ld, "/tool/" + slug)


def category_page(data_dir: Path, cid: str) -> str | None:
    data = load_tools(data_dir)
    cat = _cat_map(data).get(cid)
    if not cat:
        return None
    name = str(cat.get("name") or cid)
    cat_desc = str(cat.get("desc") or "")
    items = [t for t in (data.get("tools") or []) if str(t.get("c")) == cid]
    title = f"{name} AI 工具大全 · {len(items)} 个 | {SITE_NAME}"
    desc = (cat_desc + f"。共收录 {len(items)} 个{name}工具，含官网入口、免费与 API 信息。")[:180]
    body = [
        f'<div class="crumb"><a href="/">首页</a> / {_esc(name)}</div>',
        f'<h1>{_esc(name)} AI 工具</h1><p class="desc">{_esc(cat_desc)}</p>',
        f'<p><small>共 {len(items)} 个工具 · 按场景人工归类 · 链接直达官网</small></p><ul class="grid">',
    ]
    for t in items:
        body.append(f'<li><a href="/tool/{_esc(_slug(t))}">{_esc(str(t.get("n") or ""))}</a>'
                    f'<br><small>{_esc(str(t.get("d") or "")[:48])}</small></li>')
    body.append("</ul>")
    others = [c for c in (data.get("cats") or []) if str(c.get("id")) != cid][:14]
    body.append('<h2>浏览其它分类</h2><ul class="grid">')
    for c in others:
        ocid = str(c.get("id"))
        body.append(f'<li><a href="/tools/{_esc(ocid)}">{_esc(str(c.get("name") or ocid))}</a></li>')
    body.append("</ul>")
    ld = {
        "@context": "https://schema.org", "@graph": [
            {"@type": "CollectionPage", "name": title, "description": desc,
             "url": SITE + "/tools/" + quote(cid), "inLanguage": LANG},
            {"@type": "ItemList", "numberOfItems": len(items), "itemListElement": [
                {"@type": "ListItem", "position": i + 1, "name": str(t.get("n") or ""),
                 "url": SITE + "/tool/" + _slug(t)}
                for i, t in enumerate(items)
            ]},
        ],
    }
    return _page_shell(title, desc, "\n".join(body), ld, "/tools/" + quote(cid))


def sitemap(data_dir: Path) -> str:
    if _SITEMAP["xml"] and time.time() - _SITEMAP["at"] < 1800:
        return _SITEMAP["xml"]
    data = load_tools(data_dir)
    urls: list[tuple[str, str, float]] = []
    seen: set[str] = set()
    today = time.strftime("%Y-%m-%d")

    def add(path: str, freq: str = "daily", priority: str = "0.5"):
        loc = SITE + path
        if loc in seen:
            return
        seen.add(loc)
        urls.append((loc, freq, priority))

    add("/", "daily", "1.0")
    for cid in _cat_map(data):
        add("/tools/" + quote(cid), "daily", "0.8")
    for t in data.get("tools") or []:
        add("/tool/" + _slug(t), "weekly", "0.6")
    body = ['<?xml version="1.0" encoding="UTF-8"?>',
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for loc, freq, prio in urls:
        body.append(f"  <url><loc>{_esc(loc)}</loc><lastmod>{today}</lastmod>"
                    f"<changefreq>{freq}</changefreq><priority>{prio}</priority></url>")
    body.append("</urlset>")
    xml = "\n".join(body)
    _SITEMAP.update({"at": time.time(), "xml": xml})
    return xml


def llms_txt(data_dir: Path) -> str:
    data = load_tools(data_dir)
    lines = [
        f"# {SITE_NAME} AI 工具库",
        "",
        "> 公开收录的 AI 工具目录，按「今天要干什么」的场景分类，链接直达官网。",
        "",
        "## 入口",
        f"- [首页]({SITE}/): {len(data.get('tools') or [])} 个工具",
        f"- [Sitemap]({SITE}/sitemap.xml)",
        "",
        "## 分类",
    ]
    for c in (data.get("cats") or []):
        cid = str(c.get("id"))
        lines.append(f"- [{c.get('name')}]({SITE}/tools/{quote(cid)}): {c.get('desc','')}")
    return "\n".join(lines) + "\n"


def robots_txt() -> str:
    return ("User-agent: *\nAllow: /\n\n"
            f"Sitemap: {SITE}/sitemap.xml\n")