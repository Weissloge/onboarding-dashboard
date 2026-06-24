"""Feishu cloud docs + wiki ↔ knowledge base sync."""
from __future__ import annotations

import logging
import os
import sqlite3
import threading
import time
from datetime import datetime, timezone, timedelta
from typing import Any, Optional

import feishu_client
import knowledge_client
import sync_state

logger = logging.getLogger("onboarding.feishu_doc")

TZ_CST = timezone(timedelta(hours=8))
FEISHU_DOC_BASE = os.environ.get("FEISHU_DOC_BASE", "https://feishu.cn").rstrip("/")

# Drive / wiki file types we index (skip binary `file`, pure containers)
INDEXABLE_TYPES = frozenset({"doc", "docx", "sheet", "wiki", "bitable", "mindnote"})
FOLDER_TYPE = "folder"
SKIP_TYPES = frozenset({"file", "shortcut"})

SYNC_STATE_KEY = "feishu_docs_last_sync"
MAX_FILES_RECONCILE = int(os.environ.get("FEISHU_DOC_SYNC_MAX", "800"))
MAX_FILES_INCREMENTAL = int(os.environ.get("FEISHU_DOC_SYNC_INCREMENTAL_MAX", "300"))
MAX_DRIVE_INCREMENTAL = int(os.environ.get("FEISHU_DOC_DRIVE_INCREMENTAL_MAX", "200"))
MAX_WIKI_INCREMENTAL = int(os.environ.get("FEISHU_DOC_WIKI_INCREMENTAL_MAX", "80"))
MAX_SEARCH_INCREMENTAL = int(os.environ.get("FEISHU_DOC_SEARCH_INCREMENTAL_MAX", "200"))
MAX_FOLDER_DEPTH = int(os.environ.get("FEISHU_DOC_FOLDER_DEPTH", "12"))
API_SLEEP = float(os.environ.get("FEISHU_DOC_API_SLEEP", "0.06"))
FOLDER_CACHE_TTL = float(os.environ.get("FEISHU_FOLDER_CACHE_TTL", "300"))
_folder_list_cache: dict[str, tuple[float, dict[str, Any]]] = {}
_folder_cache_lock = threading.Lock()
# 多关键词搜索补「与我共享」等不在个人云空间目录里的文档（search_key 不能为空）
SEARCH_SEED_KEYS = [
    k.strip()
    for k in os.environ.get(
        "FEISHU_DOC_SEARCH_KEYS",
        "的,文档,会议,方案,产品,记录,计划,报告,总结,数据,"
        "2024,2025,2026,项目,面试,需求,技术,设计",
    ).split(",")
    if k.strip()
]


def feishu_external_id(kind: str, token: str) -> str:
    return f"feishu:{kind}:{token}"


def _external_id_for_desc(desc: dict) -> str:
    """Stable dedupe id: cloud docs always feishu:drive:{token}, wiki nodes feishu:wiki:{node}."""
    ft = (desc.get("file_type") or "").lower()
    tok = desc.get("token") or ""
    if ft == "wiki":
        return feishu_external_id("wiki", tok)
    obj = (desc.get("obj_token") or tok).strip()
    return feishu_external_id("drive", obj)


def _dedupe_key(desc: dict) -> str:
    return _external_id_for_desc(desc)


def build_doc_url(file_type: str, token: str) -> str:
    ft = (file_type or "").lower()
    if ft == "wiki":
        return f"{FEISHU_DOC_BASE}/wiki/{token}"
    if ft == "docx":
        return f"{FEISHU_DOC_BASE}/docx/{token}"
    if ft == "doc":
        return f"{FEISHU_DOC_BASE}/docs/{token}"
    if ft == "sheet":
        return f"{FEISHU_DOC_BASE}/sheets/{token}"
    if ft == "bitable":
        return f"{FEISHU_DOC_BASE}/base/{token}"
    if ft == "mindnote":
        return f"{FEISHU_DOC_BASE}/mindnote/{token}"
    return f"{FEISHU_DOC_BASE}/drive/folder/{token}"


def _map_doc_type(file_type: str) -> str:
    ft = (file_type or "").lower()
    if ft == "wiki":
        return "wiki"
    if ft == "sheet":
        return "sheet"
    if ft in ("doc", "docx", "bitable", "mindnote"):
        return "doc"
    return "link"


def _iso_from_unix(ts: Any) -> str:
    try:
        sec = int(ts)
        if sec > 1_000_000_000_000:
            sec //= 1000
        return datetime.fromtimestamp(sec, tz=TZ_CST).isoformat(timespec="seconds")
    except (TypeError, ValueError, OSError):
        return ""


def _api(token: str, method: str, path: str, body: Any = None, query: Optional[dict] = None) -> dict:
    time.sleep(API_SLEEP)
    return feishu_client.feishu_req(method, path, body=body, token=token, query=query)


def get_root_folder_token(token: str) -> str:
    data = _api(token, "GET", "/drive/explorer/v2/root_folder/meta")
    return (data.get("data") or {}).get("token") or ""


def list_folder_files(
    token: str,
    folder_token: str,
    *,
    page_token: str = "",
    page_size: int = 200,
) -> tuple[list[dict], str, bool]:
    query: dict[str, Any] = {"page_size": page_size}
    if folder_token:
        query["folder_token"] = folder_token
    if page_token:
        query["page_token"] = page_token
    data = _api(token, "GET", "/drive/v1/files", query=query)
    block = data.get("data") or {}
    files = block.get("files") or []
    return files, block.get("next_page_token") or "", bool(block.get("has_more"))


def list_wiki_spaces(token: str, page_token: str = "") -> tuple[list[dict], str, bool]:
    query: dict[str, Any] = {"page_size": 50}
    if page_token:
        query["page_token"] = page_token
    data = _api(token, "GET", "/wiki/v2/spaces", query=query)
    block = data.get("data") or {}
    return block.get("items") or [], block.get("page_token") or "", bool(block.get("has_more"))


def list_wiki_nodes(
    token: str,
    space_id: str,
    *,
    parent_node_token: str = "",
    page_token: str = "",
) -> tuple[list[dict], str, bool]:
    query: dict[str, Any] = {"page_size": 50}
    if parent_node_token:
        query["parent_node_token"] = parent_node_token
    if page_token:
        query["page_token"] = page_token
    data = _api(token, "GET", f"/wiki/v2/spaces/{space_id}/nodes", query=query)
    block = data.get("data") or {}
    return block.get("items") or [], block.get("page_token") or "", bool(block.get("has_more"))


def get_wiki_node(token: str, node_token: str) -> dict:
    data = _api(token, "GET", "/wiki/v2/spaces/get_node", query={"token": node_token})
    return data.get("data") or {}


def fetch_docx_raw(token: str, document_id: str) -> str:
    if not document_id:
        return ""
    try:
        data = _api(token, "GET", f"/docx/v1/documents/{document_id}/raw_content")
        return (data.get("data") or {}).get("content") or ""
    except Exception as e:
        logger.debug("docx raw_content failed %s: %s", document_id, e)
        return ""


def fetch_doc_raw(token: str, doc_token: str) -> str:
    if not doc_token:
        return ""
    try:
        data = _api(token, "GET", f"/doc/v2/{doc_token}/raw_content")
        return (data.get("data") or {}).get("content") or ""
    except Exception as e:
        logger.debug("doc raw_content failed %s: %s", doc_token, e)
        return ""


def fetch_file_text(token: str, file_type: str, file_token: str) -> str:
    ft = (file_type or "").lower()
    if ft == "docx":
        return fetch_docx_raw(token, file_token)
    if ft == "doc":
        return fetch_doc_raw(token, file_token)
    return ""


def search_accessible_docs(
    token: str,
    *,
    search_key: str,
    offset: int = 0,
    count: int = 50,
) -> tuple[list[dict], bool, int]:
    """Search docs visible to user (includes shared / collaborative). search_key is required."""
    key = (search_key or "").strip()
    if not key:
        return [], False, 0
    count = max(1, min(count, 50))
    if offset + count >= 200:
        return [], False, 0
    try:
        data = _api(
            token,
            "POST",
            "/suite/docs-api/search/object",
            body={
                "search_key": key,
                "count": count,
                "offset": offset,
                "docs_types": ["doc", "docx", "sheet", "bitable", "mindnote"],
            },
        )
        block = data.get("data") or {}
        return (
            block.get("docs_entities") or [],
            bool(block.get("has_more")),
            int(block.get("total") or 0),
        )
    except Exception as e:
        logger.warning("feishu doc search skipped (%r): %s", key[:20], e)
        return [], False, 0


def _collect_drive_files(token: str, root_token: str, limit: int) -> list[dict]:
    """BFS drive folders; yield indexable file descriptors."""
    out: list[dict] = []
    queue: list[tuple[str, int]] = [(root_token, 0)]
    seen_folders: set[str] = set()

    while queue and len(out) < limit:
        folder_token, depth = queue.pop(0)
        if folder_token in seen_folders:
            continue
        seen_folders.add(folder_token)
        page = ""
        while True:
            files, page, has_more = list_folder_files(token, folder_token, page_token=page)
            for f in files:
                ft = (f.get("type") or "").lower()
                tok = f.get("token") or ""
                if not tok:
                    continue
                if ft == "shortcut":
                    ft = (f.get("target_type") or "").lower()
                    tok = (f.get("target_token") or tok).strip()
                    if not tok or ft in SKIP_TYPES:
                        continue
                if ft == FOLDER_TYPE and depth < MAX_FOLDER_DEPTH:
                    queue.append((tok, depth + 1))
                    continue
                if ft in SKIP_TYPES:
                    continue
                if ft not in INDEXABLE_TYPES:
                    continue
                out.append(
                    {
                        "kind": "drive",
                        "token": tok,
                        "file_type": ft,
                        "title": f.get("name") or "（无标题）",
                        "url": build_doc_url(ft, tok),
                        "modified_at": _iso_from_unix(f.get("modified_time") or f.get("edit_time")),
                        "owner_id": f.get("owner_id") or "",
                        "origin_label": "云空间",
                    }
                )
                if len(out) >= limit:
                    break
            if len(out) >= limit or not has_more or not page:
                break
    return out


def _collect_wiki_files(token: str, limit: int) -> list[dict]:
    out: list[dict] = []
    space_page = ""
    while len(out) < limit:
        spaces, space_page, space_more = list_wiki_spaces(token, space_page)
        if not spaces:
            break
        for sp in spaces:
            space_id = sp.get("space_id") or ""
            if not space_id:
                continue
            node_queue: list[str] = [""]
            seen_nodes: set[str] = set()
            while node_queue and len(out) < limit:
                parent = node_queue.pop(0)
                page = ""
                while True:
                    nodes, page, has_more = list_wiki_nodes(
                        token, space_id, parent_node_token=parent, page_token=page
                    )
                    for node in nodes:
                        node_token = node.get("node_token") or ""
                        if not node_token or node_token in seen_nodes:
                            continue
                        seen_nodes.add(node_token)
                        obj_type = (node.get("obj_type") or "").lower()
                        obj_token = node.get("obj_token") or node_token
                        has_child = node.get("has_child")
                        if has_child:
                            node_queue.append(node_token)
                        if obj_type == FOLDER_TYPE or obj_type == "":
                            if obj_type != "wiki" and not obj_token:
                                continue
                        if obj_type not in INDEXABLE_TYPES and obj_type != "wiki":
                            continue
                        title = node.get("title") or sp.get("name") or "（无标题）"
                        ft = obj_type if obj_type != "wiki" else "wiki"
                        tok = node_token if ft == "wiki" else obj_token
                        out.append(
                            {
                                "kind": "wiki",
                                "token": node_token,
                                "file_type": ft,
                                "obj_token": obj_token,
                                "title": title,
                                "url": build_doc_url("wiki", node_token),
                                "modified_at": _iso_from_unix(node.get("obj_edit_time")),
                                "space_id": space_id,
                                "space_name": sp.get("name") or "",
                                "origin_label": "知识库",
                            }
                        )
                        if len(out) >= limit:
                            break
                    if len(out) >= limit or not has_more or not page:
                        break
            if len(out) >= limit:
                break
        if not space_more or not space_page:
            break
    return out


def _collect_search_files(token: str, limit: int) -> list[dict]:
    """Multi-keyword search to cover shared / collaborative cloud docs."""
    out: list[dict] = []
    seen: set[str] = set()
    for key in SEARCH_SEED_KEYS:
        if len(out) >= limit:
            break
        offset = 0
        while len(out) < limit and offset < 190:
            entities, has_more, _total = search_accessible_docs(
                token, search_key=key, offset=offset, count=min(50, limit - len(out))
            )
            if not entities:
                break
            for ent in entities:
                docs_token = ent.get("docs_token") or ent.get("token") or ""
                docs_type = (ent.get("docs_type") or ent.get("type") or "").lower()
                if not docs_token or docs_type in SKIP_TYPES:
                    continue
                if docs_type not in INDEXABLE_TYPES:
                    continue
                desc = {
                    "kind": "search",
                    "token": docs_token,
                    "file_type": docs_type,
                    "title": ent.get("title") or ent.get("name") or "（无标题）",
                    "url": ent.get("url") or build_doc_url(docs_type, docs_token),
                    "modified_at": _iso_from_unix(ent.get("edit_time") or ent.get("update_time")),
                    "origin_label": "云文档",
                }
                dk = _dedupe_key(desc)
                if dk in seen:
                    continue
                seen.add(dk)
                out.append(desc)
                if len(out) >= limit:
                    break
            offset += len(entities)
            if not has_more or len(entities) < 50:
                break
    return out


def _resolve_existing_item_id(
    conn: sqlite3.Connection, desc: dict, external_id: str
) -> str:
    """Match legacy external_id patterns (event/search) when migrating to drive:*."""
    knowledge_client.ensure_kb_tables(conn)
    conn.row_factory = sqlite3.Row
    row = conn.execute(
        "SELECT id FROM kb_items WHERE external_id=?", (external_id,)
    ).fetchone()
    if row:
        return row["id"]
    tok = (desc.get("obj_token") or desc.get("token") or "").strip()
    if not tok:
        return ""
    if external_id.startswith("feishu:drive:"):
        for kind in ("event", "search", "drive"):
            row = conn.execute(
                "SELECT id FROM kb_items WHERE external_id=?",
                (feishu_external_id(kind, tok),),
            ).fetchone()
            if row:
                return row["id"]
    row = conn.execute(
        "SELECT id FROM kb_items WHERE origin_id=? AND source_type='feishu_doc'",
        (tok,),
    ).fetchone()
    return row["id"] if row else ""


def _needs_reindex(conn: sqlite3.Connection, external_id: str, modified_at: str) -> bool:
    if not external_id:
        return True
    knowledge_client.ensure_kb_tables(conn)
    conn.row_factory = sqlite3.Row
    row = conn.execute(
        "SELECT feishu_modified_at, description FROM kb_items WHERE external_id=?",
        (external_id,),
    ).fetchone()
    if not row:
        return True
    prev = (row["feishu_modified_at"] or "").strip()
    if modified_at and prev and modified_at <= prev:
        return not (row["description"] or "").strip()
    return True


def _upsert_feishu_doc(
    conn: sqlite3.Connection,
    desc: dict,
    token: str,
    *,
    force_index: bool = False,
) -> str:
    kind = desc["kind"]
    file_token = desc["token"]
    file_type = desc["file_type"]
    external_id = _external_id_for_desc(desc)
    modified_at = desc.get("modified_at") or ""

    reindex = force_index or _needs_reindex(conn, external_id, modified_at)
    existing_id = _resolve_existing_item_id(conn, desc, external_id)
    existed = bool(existing_id)
    body_text = ""
    if reindex:
        obj_tok = desc.get("obj_token") or file_token
        ft = file_type
        if kind == "wiki" and file_type == "wiki":
            node = get_wiki_node(token, file_token)
            obj_tok = node.get("obj_token") or obj_tok
            ft = (node.get("obj_type") or "docx").lower()
        body_text = fetch_file_text(token, ft, obj_tok)

    payload: dict[str, Any] = {
            "title": desc.get("title") or "（无标题）",
            "url": desc.get("url") or "",
            "description": "",
            "tags": [],
            "source_type": "feishu_doc",
            "origin_id": file_token,
            "doc_type": _map_doc_type(file_type),
            "author": desc.get("space_name") or desc.get("origin_label") or "",
            "external_id": external_id,
            "published_at": modified_at,
            "feishu_modified_at": modified_at,
        }
    if existing_id:
        payload["id"] = existing_id

    item = knowledge_client.upsert_kb_item(
        conn,
        payload,
        index=False,
    )
    item_id = item.get("id") or ""
    if item_id and reindex:
        knowledge_client.enrich_kb_item(
            conn, item_id, reindex=True, index_body=body_text or desc.get("title") or ""
        )
        conn.execute(
            "UPDATE kb_items SET feishu_modified_at=? WHERE id=?",
            (modified_at, item_id),
        )
        conn.commit()
    if not reindex:
        return "skipped"
    return "updated" if existed else "created"


def fetch_file_meta(token: str, file_token: str, file_type: str) -> dict:
    """Batch query drive file metadata."""
    try:
        data = _api(
            token,
            "POST",
            "/drive/v1/metas/batch_query",
            body={
                "request_docs": [
                    {"doc_token": file_token, "doc_type": file_type},
                ]
            },
        )
        metas = (data.get("data") or {}).get("metas") or []
        return metas[0] if metas else {}
    except Exception as e:
        logger.debug("file meta failed %s: %s", file_token, e)
        return {}


def sync_feishu_file_event(
    conn: sqlite3.Connection,
    token: str,
    file_token: str,
    file_type: str,
) -> dict[str, Any]:
    """Sync one file from webhook (drive.file.edit_v1 etc.)."""
    ft = (file_type or "").lower()
    if ft in SKIP_TYPES or ft == FOLDER_TYPE:
        return {"skipped": True, "reason": "not indexable type"}
    if ft not in INDEXABLE_TYPES:
        return {"skipped": True, "reason": f"type {ft}"}

    meta = fetch_file_meta(token, file_token, ft)
    title = meta.get("title") or meta.get("name") or "（无标题）"
    modified_at = _iso_from_unix(meta.get("latest_modify_time") or meta.get("edit_time"))
    desc = {
        "kind": "event",
        "token": file_token,
        "file_type": ft,
        "title": title,
        "url": build_doc_url(ft, file_token),
        "modified_at": modified_at,
        "origin_label": "云文档",
    }
    result = _upsert_feishu_doc(conn, desc, token, force_index=True)
    sync_state.touch_sync_state(conn, SYNC_STATE_KEY)
    conn.commit()
    return {"file_token": file_token, "file_type": ft, "result": result, "title": title}


def sync_feishu_docs_to_kb(
    conn: sqlite3.Connection,
    token: str,
    *,
    reconcile: bool = False,
) -> dict[str, Any]:
    """Pull user's cloud docs + wikis into kb_items."""
    stats: dict[str, Any] = {
        "discovered": 0,
        "created": 0,
        "updated": 0,
        "skipped": 0,
        "errors": 0,
        "reconcile": reconcile,
    }

    try:
        root = get_root_folder_token(token)
    except Exception as e:
        logger.warning("feishu root folder failed: %s", e)
        root = ""

    descriptors: list[dict] = []
    seen: set[str] = set()

    def _add(items: list[dict]) -> None:
        for d in items:
            key = _dedupe_key(d)
            if key in seen:
                continue
            seen.add(key)
            descriptors.append(d)

    if reconcile:
        drive_lim = MAX_FILES_RECONCILE
        wiki_lim = MAX_FILES_RECONCILE
        search_lim = min(400, MAX_FILES_RECONCILE)
    else:
        drive_lim = MAX_DRIVE_INCREMENTAL
        wiki_lim = MAX_WIKI_INCREMENTAL
        search_lim = MAX_SEARCH_INCREMENTAL

    if root:
        _add(_collect_drive_files(token, root, drive_lim))
    _add(_collect_wiki_files(token, wiki_lim))
    _add(_collect_search_files(token, search_lim))

    stats["drive_scanned"] = drive_lim if root else 0
    stats["wiki_scanned"] = wiki_lim
    stats["search_scanned"] = search_lim

    stats["discovered"] = len(descriptors)

    for desc in descriptors:
        try:
            result = _upsert_feishu_doc(conn, desc, token, force_index=reconcile)
            stats[result] = stats.get(result, 0) + 1
        except Exception as e:
            stats["errors"] += 1
            logger.warning("feishu doc upsert failed %s: %s", desc.get("token"), e)

    sync_state.touch_sync_state(conn, SYNC_STATE_KEY)
    conn.commit()
    return stats


def list_feishu_folders(
    token: str,
    *,
    parent_token: str = "",
) -> dict[str, Any]:
    """List subfolders under parent (empty = root) for export folder picker."""
    cache_key = (parent_token or "").strip() or "__root__"
    now = time.time()
    with _folder_cache_lock:
        cached = _folder_list_cache.get(cache_key)
        if cached and now - cached[0] < FOLDER_CACHE_TTL:
            return cached[1]

    if not parent_token:
        parent_token = get_root_folder_token(token)
    folders: list[dict[str, str]] = []
    page = ""
    while True:
        files, page, has_more = list_folder_files(token, parent_token, page_token=page)
        for f in files:
            if (f.get("type") or "").lower() == FOLDER_TYPE:
                folders.append({"token": f.get("token") or "", "name": f.get("name") or "（文件夹）"})
        if not has_more or not page:
            break
    folders.sort(key=lambda x: x["name"])
    result = {"parent_token": parent_token, "folders": folders}
    with _folder_cache_lock:
        _folder_list_cache[cache_key] = (now, result)
    return result


def _docx_text_block(content: str) -> dict:
    return {
        "block_type": 2,
        "text": {
            "elements": [{"text_run": {"content": content[:2000]}}],
        },
    }


def export_kb_to_feishu(
    conn: sqlite3.Connection,
    token: str,
    item_id: str,
    folder_token: str,
) -> dict[str, Any]:
    """Create a Feishu docx from a KB item (reverse sync)."""
    item = knowledge_client.get_kb_item(conn, item_id)
    if not item:
        raise LookupError("知识库条目不存在")
    ok, reason = knowledge_client.kb_can_export_to_feishu(item)
    if not ok:
        raise ValueError(reason)

    if not folder_token:
        folder_token = get_root_folder_token(token)

    title = (item.get("title") or "知识库条目").strip()[:200]
    data = _api(
        token,
        "POST",
        "/docx/v1/documents",
        body={"folder_token": folder_token, "title": title},
    )
    block = data.get("data") or {}
    doc = block.get("document") or block
    document_id = doc.get("document_id") or ""
    if not document_id:
        raise RuntimeError(f"创建飞书文档失败: {data}")

    lines = [
        title,
        "",
        item.get("description") or "",
        "",
    ]
    if item.get("url"):
        lines.append(f"来源链接：{item['url']}")
    tags = item.get("tags") or []
    if tags:
        lines.append(f"标签：{', '.join(tags)}")
    body = "\n".join(lines).strip() or title

    try:
        _api(
            token,
            "POST",
            f"/docx/v1/documents/{document_id}/blocks/{document_id}/children",
            body={"children": [_docx_text_block(body)]},
        )
    except Exception as e:
        logger.warning("feishu docx content insert failed (doc created): %s", e)

    doc_url = build_doc_url("docx", document_id)
    conn.execute(
        """
        UPDATE kb_items SET feishu_export_token=?, updated_at=? WHERE id=?
        """,
        (document_id, datetime.now(tz=TZ_CST).isoformat(timespec="seconds"), item_id),
    )
    conn.commit()
    return {
        "item_id": item_id,
        "document_id": document_id,
        "url": doc_url,
        "title": title,
    }
