"""AI 工具库最小可运行后端（FastAPI）。

跑起来就三件事：
1. 静态托管前台（index.html + assets + data）；
2. 为每条工具 / 每个分类生成服务端渲染页，写进 sitemap；
3. 暴露只读 JSON 接口，方便二次开发或做小程序 / 客户端。

    uvicorn backend.app:app --host 127.0.0.1 --port 8080

环境变量：
    AITOOLS_SITE       站点公网地址，默认 https://myaitools.icu
    AITOOLS_SITE_NAME  站点名，默认 AI精品
    AITOOLS_DATA_DIR   数据目录，默认 ./data
"""
from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, Response
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from . import pages, store

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = store.DATA_DIR

app = FastAPI(title="AI 工具库", docs_url="/api/docs", redoc_url=None)

app.mount("/assets", StaticFiles(directory=ROOT / "assets"), name="assets")
app.mount("/data", StaticFiles(directory=DATA_DIR), name="data")


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(ROOT / "index.html", media_type="text/html; charset=utf-8")


# ---------------------------------------------------------------------------
# 服务端渲染页（SEO 主战场）
# ---------------------------------------------------------------------------
@app.get("/tool/{slug}", include_in_schema=False)
def tool_detail(slug: str):
    page = pages.tool_page(DATA_DIR, slug)
    if not page:
        raise HTTPException(status_code=404, detail="工具不存在")
    return HTMLResponse(page, headers={"Cache-Control": "public, max-age=3600"})


@app.get("/tools/{cid}", include_in_schema=False)
def category(cid: str):
    page = pages.category_page(DATA_DIR, cid)
    if not page:
        raise HTTPException(status_code=404, detail="分类不存在")
    return HTMLResponse(page, headers={"Cache-Control": "public, max-age=3600"})


@app.get("/sitemap.xml", include_in_schema=False)
def sitemap():
    return Response(pages.sitemap(DATA_DIR), media_type="application/xml; charset=utf-8",
                    headers={"Cache-Control": "public, max-age=1800"})


@app.get("/llms.txt", include_in_schema=False)
def llms():
    return PlainTextResponse(pages.llms_txt(DATA_DIR), media_type="text/plain; charset=utf-8")


@app.get("/robots.txt", include_in_schema=False)
def robots():
    return PlainTextResponse(pages.robots_txt(), media_type="text/plain; charset=utf-8")


# ---------------------------------------------------------------------------
# 只读接口
# ---------------------------------------------------------------------------
@app.get("/api/catalog")
def api_catalog():
    catalog = store.merged_catalog()
    return {
        "brand": catalog["brand"],
        "updated": catalog["updated"],
        "total": catalog["total"],
        "cats": catalog["cats"],
    }


@app.get("/api/tools")
def api_tools(
    q: str = "",
    cat: str = "",
    tag: str = "",
    page: int = Query(1, ge=1),
    page_size: int = Query(30, ge=1, le=200),
):
    return store.query_tools(q=q, cat=cat, tag=tag, page=page, page_size=page_size)


@app.get("/api/tools/{slug}")
def api_tool(slug: str):
    row = store.find_tool(slug)
    if not row:
        raise HTTPException(status_code=404, detail="工具不存在")
    return row


@app.get("/api/stats")
def api_stats():
    return store.stats()