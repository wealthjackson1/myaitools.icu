"""AI 工具库数据层：基线 + 覆盖层合并。

结构
----
* 基线 ``data/ai-tools.json``：采集重建产物，脚本直接覆盖，不改它；
* 覆盖层 ``data/overlay.json``（可选）：人工修正、隐藏、精选、手工新增条目与分类；
* 对外读取 = 基线 + 覆盖层合并；``publish_static()`` 把合并结果原子回写基线，
  前台刷新即可见，覆盖层在下次重建后依然保留。

所有写入原子落盘（临时文件 + fsync + os.replace），读写加线程锁，避免并发写坏 JSON。
"""
from __future__ import annotations

import json
import os
import tempfile
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .diff import norm_key

TZ = timezone(timedelta(hours=8))
ROOT = Path(__file__).resolve().parent.parent          # 仓库里的 ai-tools/ 目录
DATA_DIR = Path(os.environ.get("AITOOLS_DATA_DIR") or (ROOT / "data"))
BASELINE_PATH = DATA_DIR / "ai-tools.json"
OVERLAY_PATH = DATA_DIR / "overlay.json"

_LOCK = threading.RLock()


def _now() -> str:
    return datetime.now(TZ).strftime("%Y-%m-%dT%H:%M:%S%z")


def _read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default
    return data if isinstance(data, type(default)) else default


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def load_baseline() -> dict[str, Any]:
    data = _read_json(BASELINE_PATH, {})
    if not isinstance(data, dict):
        return {"cats": [], "tools": []}
    data.setdefault("cats", [])
    data.setdefault("tools", [])
    return data


def load_overlay() -> dict[str, Any]:
    raw = _read_json(OVERLAY_PATH, {})
    if not isinstance(raw, dict):
        raw = {}
    raw.setdefault("tools", {})
    raw.setdefault("manual_tools", [])
    raw.setdefault("cats", {})
    raw.setdefault("manual_cats", [])
    raw.setdefault("meta", {})
    return raw


def merged_catalog(include_hidden: bool = False) -> dict[str, Any]:
    """基线 + 覆盖层合并，返回前台与接口共用的目录结构。"""
    baseline = load_baseline()
    overlay = load_overlay()

    cats: list[dict[str, Any]] = []
    base_cats = {str(c.get("id")): dict(c) for c in baseline.get("cats", []) if isinstance(c, dict)}
    for ident, cat in base_cats.items():
        patch = overlay.get("cats", {}).get(ident) or {}
        if patch.get("hidden") and not include_hidden:
            continue
        row = dict(cat)
        for field in ("name", "ico", "desc"):
            if patch.get(field):
                row[field] = patch[field]
        if "order" in patch:
            row["order"] = patch["order"]
        cats.append(row)
    for cat in overlay.get("manual_cats", []):
        if not isinstance(cat, dict):
            continue
        ident = str(cat.get("id") or "")
        if ident in base_cats:
            continue
        row = dict(cat)
        row.setdefault("ico", "✦")
        cats.append(row)

    tools: list[dict[str, Any]] = []
    seen: set[str] = set()

    def _push(row: dict[str, Any], source: str) -> None:
        key = norm_key(row.get("u", ""))
        if key in seen:
            return
        seen.add(key)
        out = dict(row)
        out["key"] = key
        out["source_type"] = source
        tools.append(out)

    for item in baseline.get("tools", []):
        if not isinstance(item, dict):
            continue
        key = norm_key(item.get("u", ""))
        patch = overlay.get("tools", {}).get(key) or {}
        if patch.get("status") == "hidden" and not include_hidden:
            continue
        row = dict(item)
        for field in ("n", "u", "d", "c", "g", "r", "slug"):
            if patch.get(field) is not None:
                row[field] = patch[field]
        if "pk" in patch:
            row["pk"] = 1 if patch["pk"] else 0
        row["status"] = patch.get("status") or "published"
        row["updated_at"] = patch.get("updated_at") or ""
        _push(row, "crawled")

    for item in overlay.get("manual_tools", []):
        if not isinstance(item, dict):
            continue
        row = dict(item)
        row["status"] = "published"
        _push(row, "manual")

    tools.sort(key=lambda t: (-int(1 if t.get("pk") else 0), str(t.get("c") or ""), str(t.get("n") or "")))
    return {
        "brand": baseline.get("brand", "AI精品"),
        "updated": baseline.get("updated", ""),
        "source_note": baseline.get("source_note", ""),
        "cats": cats,
        "tools": tools,
        "total": len(tools),
    }


def query_tools(q: str = "", cat: str = "", tag: str = "",
                page: int = 1, page_size: int = 30) -> dict[str, Any]:
    """只读检索：关键词、分类、标签 + 分页。"""
    rows = merged_catalog()["tools"]
    needle = str(q or "").strip().lower()
    if needle:
        rows = [r for r in rows if needle in f"{r.get('n','')} {r.get('d','')} {r.get('u','')} {r.get('r','')}".lower()]
    if cat:
        rows = [r for r in rows if r.get("c") == cat]
    if tag:
        rows = [r for r in rows if tag.lower() in [str(x).lower() for x in (r.get("g") or [])]]

    total = len(rows)
    page = max(1, int(page or 1))
    page_size = max(1, min(200, int(page_size or 30)))
    start = (page - 1) * page_size
    return {
        "items": rows[start:start + page_size],
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": (total + page_size - 1) // page_size,
    }


def find_tool(ident: str) -> dict[str, Any] | None:
    """按 slug 或 norm_key 定位条目；slug 优先。"""
    ident = str(ident or "").strip()
    if not ident:
        return None
    for row in merged_catalog()["tools"]:
        if row.get("slug") == ident or row.get("key") == ident:
            return row
    return None


def publish_static() -> dict[str, Any]:
    """把合并后的目录原子回写基线文件，前台刷新即生效。"""
    with _LOCK:
        catalog = merged_catalog(include_hidden=False)
        payload = {
            "brand": catalog["brand"],
            "updated": _now()[:16].replace("T", " "),
            "source_note": catalog["source_note"],
            "cats": catalog["cats"],
            "tools": catalog["tools"],
            "total": len(catalog["tools"]),
        }
        _write_json(BASELINE_PATH, payload)
        return {"total": payload["total"], "cats": len(payload["cats"])}


def stats() -> dict[str, Any]:
    catalog = merged_catalog()
    tools = catalog["tools"]
    return {
        "tools": len(tools),
        "cats": len(catalog["cats"]),
        "pinned": sum(1 for t in tools if t.get("pk")),
        "with_api": sum(1 for t in tools if "api" in [str(x).lower() for x in (t.get("g") or [])]),
        "updated": catalog["updated"],
    }