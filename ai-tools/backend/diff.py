# -*- coding: utf-8 -*-
"""工具库版本差异：对比新旧 ai-tools.json，产出前台「最新收录 / 更新 / 下线」清单。

设计要点
--------
* 主键 = 域名(去 www) + URL path，忽略协议与查询参数。换链接但同名的工具会合并成
  「链接更新」，不会误报成一增一删。
* 纯标准库、无包依赖：既能被服务 import，也能在构建脚本里直接跑。
* 产物是静态文件 ``data/ai-tools-diff.json``，前台直接 fetch，不额外增加接口。

命令行::

    python -m backend.diff --prev old.json --cur new.json --out data/ai-tools-diff.json
    python -m backend.diff --cur data/ai-tools.json --out data/ai-tools-diff.json   # 只建基线
"""
from __future__ import annotations

import argparse
import datetime as _dt
import io
import json
import os
import re
import tempfile
from urllib.parse import urlsplit

SCHEMA = 1
KEEP = 12  # 往期更新保留几轮

FIELDS = (
    ("n", "名称调整"),
    ("u", "链接更新"),
    ("d", "简介更新"),
    ("c", "分类调整"),
    ("g", "标签变化"),
    ("pk", "精选状态"),
    ("r", "推荐语更新"),
)


def now_iso() -> str:
    return _dt.datetime.now().astimezone().isoformat(timespec="seconds")


def norm_key(u: str) -> str:
    """稳定主键：域名(去 www) + path。"""
    try:
        p = urlsplit((u or "").strip())
        host = (p.netloc or "").lower()
        if host.startswith("www."):
            host = host[4:]
        path = (p.path or "/").rstrip("/") or "/"
        return host + path
    except Exception:
        return (u or "").strip().lower()


def norm_name(n: str) -> str:
    return re.sub(r"\s+", " ", (n or "")).strip().lower()


def load_json(path: str):
    with io.open(path, encoding="utf-8") as f:
        return json.load(f)


def cat_names(payload: dict) -> dict:
    return {c.get("id", ""): c.get("name", c.get("id", "")) for c in (payload or {}).get("cats", [])}


def tool_view(t: dict, cats: dict | None = None) -> dict:
    """输出给前台的工具卡片：保留跳转所需字段 + 可读分类名 + 稳定 key。"""
    v = {k: t[k] for k in ("n", "u", "d", "c", "g", "pk", "r") if t.get(k) is not None}
    v["key"] = norm_key(t.get("u", ""))
    if cats:
        v["cat_name"] = cats.get(t.get("c", ""), "")
    return v


def _field_changes(old: dict, new: dict):
    labels, before = [], {}
    for key, label in FIELDS:
        a, b = old.get(key), new.get(key)
        if key == "g":
            a, b = sorted(a or []), sorted(b or [])
        elif key == "pk":
            a, b = bool(a), bool(b)
        if a != b:
            labels.append(label)
            before[key] = old.get(key)
    return labels, before


def _sort_key(t: dict):
    return (-(1 if t.get("pk") else 0), t.get("c", ""), t.get("n", ""))


def compute_diff(prev: dict | None, cur: dict, when: str | None = None,
                 note: str = "", cat_map_prev: dict | None = None) -> dict:
    """对比两版数据，返回一次更新的完整差异记录。"""
    when = when or now_iso()
    cur = cur or {}
    cats_cur = cat_names(cur)
    cats_prev = cat_map_prev if cat_map_prev is not None else cat_names(prev or {})

    base = {
        "schema": SCHEMA,
        "generated": when,
        "updated": cur.get("updated", ""),
        "prev_updated": (prev or {}).get("updated", ""),
        "prev_total": (prev or {}).get("total", len((prev or {}).get("tools", []))),
        "total": cur.get("total", len(cur.get("tools", []))),
        "counts": {"added": 0, "changed": 0, "removed": 0},
        "added": [], "changed": [], "removed": [],
        "note": note,
    }

    # 首次部署只建立基线，不把 1500+ 条全报成新增
    if not prev or not prev.get("tools"):
        base["bootstrap"] = True
        base["note"] = note or "首次建立版本基线，下一次更新开始显示差异"
        return base

    prev_map = {}
    for t in prev.get("tools", []):
        prev_map.setdefault(norm_key(t.get("u", "")), t)
    cur_map = {}
    for t in cur.get("tools", []):
        cur_map.setdefault(norm_key(t.get("u", "")), t)

    added_keys = [k for k in cur_map if k not in prev_map]
    removed_keys = set(k for k in prev_map if k not in cur_map)
    changed = []

    for k in cur_map:
        if k not in prev_map:
            continue
        old, new = prev_map[k], cur_map[k]
        labels, before = _field_changes(old, new)
        if labels:
            item = tool_view(new, cats_cur)
            item["changes"] = labels
            item["from"] = before
            changed.append(item)

    # 换链接/换域名但同名：合并为「链接更新」，避免一增一删的误报
    by_name = {}
    for k in removed_keys:
        by_name.setdefault(norm_name(prev_map[k].get("n", "")), []).append(k)
    for k in list(added_keys):
        nm = norm_name(cur_map[k].get("n", ""))
        pair = by_name.get(nm)
        if not pair:
            continue
        rk = pair.pop(0)
        old, new = prev_map[rk], cur_map[k]
        labels, before = _field_changes(old, new)
        if "链接更新" not in labels:
            labels.insert(0, "链接更新")
            before["u"] = old.get("u")
        item = tool_view(new, cats_cur)
        item["changes"] = labels
        item["from"] = before
        changed.append(item)
        added_keys.remove(k)
        removed_keys.discard(rk)

    added = [tool_view(cur_map[k], cats_cur) for k in added_keys]
    removed = [tool_view(prev_map[k], cats_prev) for k in removed_keys]

    added.sort(key=_sort_key)
    changed.sort(key=_sort_key)
    removed.sort(key=_sort_key)

    base["added"] = added
    base["changed"] = changed
    base["removed"] = removed
    base["counts"] = {"added": len(added), "changed": len(changed), "removed": len(removed)}
    base["bootstrap"] = False
    return base


def has_changes(diff: dict) -> bool:
    c = diff.get("counts", {})
    return bool(c.get("added") or c.get("changed") or c.get("removed"))


def signature(diff: dict) -> str:
    """变更指纹：同一批变更重复构建时不重复计入历史（不依赖时间戳）。"""
    parts = [
        diff.get("counts", {}),
        [x.get("key", "") for x in diff.get("added", [])],
        [x.get("key", "") for x in diff.get("changed", [])],
        [x.get("key", "") for x in diff.get("removed", [])],
        diff.get("prev_total"), diff.get("total"),
    ]
    return json.dumps(parts, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def build_file(prev: dict | None, cur: dict, out_path: str, keep: int = KEEP,
               when: str | None = None, note: str = "",
               cat_map_prev: dict | None = None, history: list | None = None) -> dict:
    """算差异并原子写 ai-tools-diff.json；返回写出的完整内容。"""
    diff = compute_diff(prev, cur, when=when, note=note, cat_map_prev=cat_map_prev)
    diff["sig"] = signature(diff)

    if history is None:
        try:
            history = list(load_json(out_path).get("history", []))
        except (OSError, ValueError, AttributeError):
            history = []
    if has_changes(diff) and not diff.get("bootstrap"):
        history = [h for h in history if h.get("sig") != diff["sig"]]
        history = [diff] + history
        history = history[:keep]

    payload = {
        "schema": SCHEMA,
        "latest": diff,
        "history": history,
        "checked_at": diff["generated"],
        "checked_total": diff["total"],
    }
    _atomic_write(out_path, payload)
    return payload


def _atomic_write(path: str, payload: dict) -> None:
    d = os.path.dirname(os.path.abspath(path))
    if d and not os.path.isdir(d):
        os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".aitools-diff-", dir=d)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def main() -> None:
    ap = argparse.ArgumentParser(description="生成 AI 工具库版本差异文件")
    ap.add_argument("--prev", help="上一版 ai-tools.json（省略则只建立基线）")
    ap.add_argument("--cur", required=True, help="当前版 ai-tools.json")
    ap.add_argument("--out", required=True, help="输出的 ai-tools-diff.json")
    ap.add_argument("--keep", type=int, default=KEEP)
    ap.add_argument("--note", default="")
    a = ap.parse_args()
    prev = load_json(a.prev) if a.prev else None
    cur = load_json(a.cur)
    out = build_file(prev, cur, a.out, keep=a.keep, note=a.note)
    d = out["latest"]
    print("generated", d["generated"], "prev_total", d["prev_total"], "total", d["total"],
          "counts", d["counts"], "history", len(out["history"]))


if __name__ == "__main__":
    main()