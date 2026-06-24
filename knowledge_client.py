"""Knowledge base — document index for RAG search (Agent integration later)."""
from __future__ import annotations

import json
import logging
import os
import sqlite3
import uuid
from datetime import datetime, timezone, timedelta
from typing import Any, Optional

import embedding_client
import knowledge_summarize

logger = logging.getLogger("onboarding.knowledge")

TZ_CST = timezone(timedelta(hours=8))

KB_SOURCE_TYPES = ("intel", "output", "shared", "manual", "feishu_doc")
KB_SOURCE_LABELS = {
    "intel": "资讯沉淀",
    "output": "产出",
    "shared": "他人分享",
    "manual": "手动",
    "feishu_doc": "飞书文档",
}
KB_DOC_TYPES = ("doc", "sheet", "wiki", "link", "note", "video", "image")
KB_DOC_TYPE_LABELS = {
    "doc": "文档",
    "sheet": "表格",
    "wiki": "知识页",
    "link": "链接",
    "note": "笔记",
    "video": "视频",
    "image": "图像",
}
LINK_CONFIDENCES = ("high", "medium", "low", "none")

# 主观：用户可改；客观：来源同步字段（非 manual 不可 PATCH）
KB_SUBJECTIVE_FIELDS = frozenset(
    {"description", "tags", "todo_id", "goal_id", "link_confidence"}
)
KB_MANUAL_FIELDS = frozenset({"title", "url", "doc_type", "author"})
KB_SOURCED_TYPES = frozenset({"intel", "shared", "feishu_doc"})

KB_DISPLAY_CATEGORIES = ("external", "feishu_cloud", "feishu_wiki")
KB_DISPLAY_CATEGORY_LABELS = {
    "external": "外部文档",
    "feishu_cloud": "飞书文档",
    "feishu_wiki": "飞书知识库",
}

_FEISHU_WIKI_SQL = """
    source_type = 'feishu_doc' AND (
        external_id LIKE 'feishu:wiki:%' OR doc_type = 'wiki'
        OR author LIKE '%知识库%' OR author LIKE '%Wiki%'
    )
"""


def kb_display_category(item: dict[str, Any]) -> str:
    """UI bucket: external | feishu_cloud | feishu_wiki."""
    st = (item.get("source_type") or "").strip()
    if st != "feishu_doc":
        return "external"
    ext = (item.get("external_id") or "").strip()
    if ext.startswith("feishu:wiki:"):
        return "feishu_wiki"
    doc_type = (item.get("doc_type") or "").strip().lower()
    if doc_type == "wiki":
        return "feishu_wiki"
    author = (item.get("author") or "").strip()
    if "知识库" in author or "Wiki" in author or author.lower() == "wiki":
        return "feishu_wiki"
    return "feishu_cloud"


def _category_where(category: str) -> tuple[str, list[Any]]:
    c = (category or "").strip()
    if c == "output":
        return " AND source_type = 'output'", []
    if c == "external":
        return " AND source_type != 'feishu_doc'", []
    if c == "feishu_wiki":
        return f" AND ({_FEISHU_WIKI_SQL.strip()})", []
    if c == "feishu_cloud":
        return f" AND source_type = 'feishu_doc' AND NOT ({_FEISHU_WIKI_SQL.strip()})", []
    return "", []


def _map_source_type_filter(source_type: str) -> str:
    """Map legacy source_type filter to display category."""
    st = (source_type or "").strip()
    if st == "feishu_doc":
        return ""
    if st in KB_SOURCE_TYPES and st != "feishu_doc":
        return "external"
    return ""


def _resolve_list_category(*, category: str = "", source_type: str = "") -> str:
    c = (category or "").strip()
    if c in KB_DISPLAY_CATEGORIES or c == "output":
        return c
    if (source_type or "").strip() == "feishu_doc":
        return ""
    if (source_type or "").strip() in KB_SOURCE_TYPES:
        return "external"
    return ""

_VIDEO_HINTS = (
    "youtube.com",
    "youtu.be",
    "bilibili.com/video",
    "b23.tv",
    "vimeo.com",
    "douyin.com",
)
_IMAGE_HINTS = (".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg", "/image", "imgur.com")


def ensure_kb_tables(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS kb_items (
            id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            description TEXT DEFAULT '',
            url TEXT DEFAULT '',
            tags TEXT DEFAULT '[]',
            source_type TEXT NOT NULL DEFAULT 'manual',
            origin_id TEXT DEFAULT '',
            doc_type TEXT DEFAULT 'link',
            author TEXT DEFAULT '',
            todo_id TEXT DEFAULT '',
            goal_id TEXT DEFAULT '',
            link_confidence TEXT DEFAULT 'none',
            external_id TEXT DEFAULT '',
            published_at TEXT DEFAULT '',
            embed_text TEXT DEFAULT '',
            embedding BLOB,
            embedding_model TEXT DEFAULT '',
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            updated_at TEXT NOT NULL DEFAULT (datetime('now'))
        );
        CREATE INDEX IF NOT EXISTS idx_kb_source ON kb_items(source_type);
        CREATE INDEX IF NOT EXISTS idx_kb_created ON kb_items(created_at);
        CREATE INDEX IF NOT EXISTS idx_kb_source_created ON kb_items(source_type, created_at DESC);
        CREATE INDEX IF NOT EXISTS idx_kb_goal ON kb_items(goal_id);
        CREATE INDEX IF NOT EXISTS idx_kb_todo ON kb_items(todo_id);
        CREATE UNIQUE INDEX IF NOT EXISTS idx_kb_external
            ON kb_items(external_id) WHERE external_id != '';
        """
    )
    conn.commit()
    _migrate_kb_schema(conn)


def _migrate_kb_schema(conn: sqlite3.Connection) -> None:
    """Drop legacy read_status column if present (kb v1.7.60+)."""
    try:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(kb_items)")}
    except sqlite3.OperationalError:
        return
    if "read_status" in cols:
        conn.executescript(
            """
            CREATE TABLE kb_items_new (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                description TEXT DEFAULT '',
                url TEXT DEFAULT '',
                tags TEXT DEFAULT '[]',
                source_type TEXT NOT NULL DEFAULT 'manual',
                origin_id TEXT DEFAULT '',
                doc_type TEXT DEFAULT 'link',
                author TEXT DEFAULT '',
                todo_id TEXT DEFAULT '',
                goal_id TEXT DEFAULT '',
                link_confidence TEXT DEFAULT 'none',
                external_id TEXT DEFAULT '',
                published_at TEXT DEFAULT '',
                embed_text TEXT DEFAULT '',
                embedding BLOB,
                embedding_model TEXT DEFAULT '',
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                updated_at TEXT NOT NULL DEFAULT (datetime('now'))
            );
            INSERT INTO kb_items_new(
                id, title, description, url, tags, source_type, origin_id, doc_type, author,
                todo_id, goal_id, link_confidence, external_id, published_at,
                embed_text, embedding, embedding_model, created_at, updated_at
            )
            SELECT
                id, title, description, url, tags, source_type, origin_id, doc_type, author,
                todo_id, goal_id, link_confidence, external_id, published_at,
                embed_text, embedding, embedding_model, created_at, updated_at
            FROM kb_items;
            DROP TABLE kb_items;
            ALTER TABLE kb_items_new RENAME TO kb_items;
            CREATE INDEX IF NOT EXISTS idx_kb_source ON kb_items(source_type);
            CREATE INDEX IF NOT EXISTS idx_kb_created ON kb_items(created_at);
            CREATE INDEX IF NOT EXISTS idx_kb_goal ON kb_items(goal_id);
            CREATE INDEX IF NOT EXISTS idx_kb_todo ON kb_items(todo_id);
            CREATE UNIQUE INDEX IF NOT EXISTS idx_kb_external
                ON kb_items(external_id) WHERE external_id != '';
            """
        )
        conn.commit()
        logger.info("kb_items migrated: dropped read_status column")
        cols = {r[1] for r in conn.execute("PRAGMA table_info(kb_items)")}
    for col, ddl in (
        ("feishu_export_token", "TEXT DEFAULT ''"),
        ("feishu_modified_at", "TEXT DEFAULT ''"),
    ):
        if col not in cols:
            conn.execute(f"ALTER TABLE kb_items ADD COLUMN {col} {ddl}")
            conn.commit()
            logger.info("kb_items added column %s", col)
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_kb_source_created ON kb_items(source_type, created_at DESC)"
    )
    conn.commit()


def infer_doc_type(url: str = "", title: str = "", explicit: str = "") -> str:
    if explicit and explicit in KB_DOC_TYPES:
        return explicit
    u = (url or "").lower()
    t = (title or "").lower()
    if any(h in u for h in _VIDEO_HINTS) or "视频" in t:
        return "video"
    if any(h in u for h in _IMAGE_HINTS) or "图像" in t or "图片" in t:
        return "image"
    if "feishu.cn" in u or "larksuite.com" in u:
        if "sheet" in u or "表格" in t:
            return "sheet"
        if "wiki" in u:
            return "wiki"
        return "doc"
    if "notion" in u or "confluence" in u or "docs.google.com/document" in u:
        return "doc"
    if "docs.google.com/spreadsheets" in u:
        return "sheet"
    return "link"


def _now_iso() -> str:
    return datetime.now(tz=TZ_CST).isoformat(timespec="seconds")


def _tags_to_json(tags: Any) -> str:
    if isinstance(tags, str):
        try:
            parsed = json.loads(tags)
            if isinstance(parsed, list):
                return json.dumps([str(t) for t in parsed if str(t).strip()][:12], ensure_ascii=False)
        except json.JSONDecodeError:
            pass
        return json.dumps([t.strip() for t in tags.split(",") if t.strip()][:12], ensure_ascii=False)
    if isinstance(tags, list):
        return json.dumps([str(t).strip() for t in tags if str(t).strip()][:12], ensure_ascii=False)
    return "[]"


def _tags_from_json(raw: Any) -> list[str]:
    if isinstance(raw, list):
        return [str(t) for t in raw if str(t).strip()]
    try:
        data = json.loads(raw or "[]")
        if isinstance(data, list):
            return [str(t) for t in data]
    except (json.JSONDecodeError, TypeError):
        pass
    return []


def kb_editable_fields(source_type: str) -> list[str]:
    st = (source_type or "manual").strip()
    fields = set(KB_SUBJECTIVE_FIELDS)
    if st in ("manual", "output"):
        fields |= KB_MANUAL_FIELDS
    return sorted(fields)


def kb_can_export_to_feishu(item: dict[str, Any]) -> tuple[bool, str]:
    if (item.get("source_type") or "") == "feishu_doc":
        return False, "来自飞书的文档已在云空间，无需反向同步"
    if (item.get("feishu_export_token") or "").strip():
        return False, "已同步到飞书云文档"
    if (item.get("external_id") or "").startswith("feishu:"):
        return False, "该条目已关联飞书文档"
    return True, ""


def row_to_dict(row: sqlite3.Row, *, include_embedding: bool = False) -> dict[str, Any]:
    d = dict(row)
    d.pop("read_status", None)
    d["tags"] = _tags_from_json(d.get("tags") or "[]")
    d["source_label"] = KB_SOURCE_LABELS.get(d.get("source_type") or "", d.get("source_type"))
    cat = kb_display_category(d)
    d["display_category"] = cat
    d["display_category_label"] = KB_DISPLAY_CATEGORY_LABELS.get(cat, cat)
    d["doc_type_label"] = KB_DOC_TYPE_LABELS.get(d.get("doc_type") or "link", "链接")
    d["editable_fields"] = kb_editable_fields(d.get("source_type") or "manual")
    d["is_sourced"] = (d.get("source_type") or "") in KB_SOURCED_TYPES
    can, reason = kb_can_export_to_feishu(d)
    d["can_export_to_feishu"] = can
    d["export_blocked_reason"] = reason
    export_tok = (d.get("feishu_export_token") or "").strip()
    if export_tok:
        base = os.environ.get("FEISHU_DOC_BASE", "https://feishu.cn").rstrip("/")
        d["feishu_export_url"] = f"{base}/docx/{export_tok}"
    else:
        d["feishu_export_url"] = ""
    if not include_embedding:
        d.pop("embedding", None)
        d.pop("embed_text", None)
    return d


def enrich_kb_display(conn: sqlite3.Connection, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not items:
        return items
    goal_ids = {i["goal_id"] for i in items if i.get("goal_id")}
    todo_ids = {i["todo_id"] for i in items if i.get("todo_id")}
    goals: dict[str, str] = {}
    todos: dict[str, str] = {}
    if goal_ids:
        ph = ",".join("?" * len(goal_ids))
        for r in conn.execute(
            f"SELECT id, title FROM goals WHERE id IN ({ph})", list(goal_ids)
        ):
            goals[r[0]] = r[1]
    if todo_ids:
        ph = ",".join("?" * len(todo_ids))
        for r in conn.execute(
            f"SELECT id, title FROM todos WHERE id IN ({ph})", list(todo_ids)
        ):
            todos[r[0]] = r[1]
    for item in items:
        link_tags: list[str] = []
        gid = item.get("goal_id") or ""
        tid = item.get("todo_id") or ""
        if gid and goals.get(gid):
            link_tags.append("目标·" + (goals[gid][:24] or gid))
        if tid and todos.get(tid):
            link_tags.append("待办·" + (todos[tid][:24] or tid))
        item["link_tags"] = link_tags
    return items


def _embed_document_text(title: str, description: str, tags: list[str]) -> str:
    tag_str = " ".join(tags[:8])
    return f"{title.strip()}\n\n{description.strip()}\n\n{tag_str}".strip()


def _embedding_current(conn: sqlite3.Connection, item_id: str, embed_text: str) -> bool:
    """True when stored vector matches the text we would embed (skip recompute)."""
    if not embedding_client.embedding_configured():
        return True
    normalized = embed_text[:8000]
    conn.row_factory = sqlite3.Row
    row = conn.execute(
        "SELECT embedding, embed_text FROM kb_items WHERE id=?",
        (item_id,),
    ).fetchone()
    if not row or not row["embedding"]:
        return False
    return (row["embed_text"] or "") == normalized


def _compute_and_store_embedding(
    conn: sqlite3.Connection, item_id: str, embed_text: str
) -> bool:
    if not embedding_client.embedding_configured():
        return False
    if _embedding_current(conn, item_id, embed_text):
        return True
    try:
        vec, model = embedding_client.embed_text(embed_text)
        conn.execute(
            """
            UPDATE kb_items SET embedding=?, embedding_model=?, embed_text=?, updated_at=?
            WHERE id=?
            """,
            (
                embedding_client.pack_embedding(vec),
                model,
                embed_text[:8000],
                _now_iso(),
                item_id,
            ),
        )
        return True
    except Exception as e:
        logger.warning("kb embedding failed for %s: %s", item_id, e)
        return False


def enrich_kb_item(
    conn: sqlite3.Connection,
    item_id: str,
    *,
    reindex: bool = False,
    index_body: str = "",
) -> dict[str, Any]:
    """Generate description/tags + embedding for one item."""
    ensure_kb_tables(conn)
    conn.row_factory = sqlite3.Row
    row = conn.execute("SELECT * FROM kb_items WHERE id=?", (item_id,)).fetchone()
    if not row:
        raise LookupError("kb item not found")
    item = dict(row)
    body = (index_body or "").strip() or item.get("description") or item.get("title") or ""
    if reindex or not (item.get("description") or "").strip():
        enriched = knowledge_summarize.enrich_item_text(
            title=item.get("title") or "",
            body=body,
            url=item.get("url") or "",
            source_name=KB_SOURCE_LABELS.get(item.get("source_type") or "", ""),
            source_type=item.get("source_type") or "",
        )
        tags_json = _tags_to_json(enriched.get("tags") or [])
        conn.execute(
            """
            UPDATE kb_items SET description=?, tags=?, updated_at=? WHERE id=?
            """,
            (enriched.get("description") or item.get("title"), tags_json, _now_iso(), item_id),
        )
        conn.commit()
        item["description"] = enriched.get("description")
        item["tags"] = _tags_from_json(tags_json)

    tags = _tags_from_json(item.get("tags") or "[]")
    embed_text = _embed_document_text(
        item.get("title") or "", item.get("description") or "", tags
    )
    _compute_and_store_embedding(conn, item_id, embed_text)
    conn.commit()
    return get_kb_item(conn, item_id) or {}


def upsert_kb_item(conn: sqlite3.Connection, data: dict[str, Any], *, index: bool = True) -> dict[str, Any]:
    ensure_kb_tables(conn)
    now = _now_iso()
    external_id = (data.get("external_id") or "").strip()
    if external_id:
        conn.row_factory = sqlite3.Row
        existing = conn.execute(
            "SELECT id FROM kb_items WHERE external_id=?", (external_id,)
        ).fetchone()
        if existing:
            data["id"] = existing["id"]

    item_id = (data.get("id") or ("k" + uuid.uuid4().hex[:10])).strip()
    source_type = (data.get("source_type") or "manual").strip()
    if source_type not in KB_SOURCE_TYPES:
        source_type = "manual"
    doc_type = infer_doc_type(
        (data.get("url") or "").strip(),
        (data.get("title") or "").strip(),
        (data.get("doc_type") or "").strip(),
    )
    link_conf = (data.get("link_confidence") or "none").strip()
    if link_conf not in LINK_CONFIDENCES:
        link_conf = "none"

    tags_json = _tags_to_json(data.get("tags") or [])

    conn.execute(
        """
        INSERT INTO kb_items(
            id, title, description, url, tags, source_type, origin_id, doc_type, author,
            todo_id, goal_id, link_confidence, external_id, published_at,
            feishu_export_token, feishu_modified_at,
            created_at, updated_at
        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT(id) DO UPDATE SET
            title=excluded.title,
            description=CASE WHEN excluded.description != '' THEN excluded.description ELSE kb_items.description END,
            url=excluded.url,
            tags=CASE WHEN excluded.tags != '[]' THEN excluded.tags ELSE kb_items.tags END,
            source_type=excluded.source_type,
            origin_id=excluded.origin_id,
            doc_type=excluded.doc_type,
            author=excluded.author,
            todo_id=excluded.todo_id,
            goal_id=excluded.goal_id,
            link_confidence=excluded.link_confidence,
            external_id=excluded.external_id,
            published_at=excluded.published_at,
            feishu_modified_at=CASE WHEN excluded.feishu_modified_at != '' THEN excluded.feishu_modified_at ELSE kb_items.feishu_modified_at END,
            updated_at=excluded.updated_at
        """,
        (
            item_id,
            (data.get("title") or "").strip() or "（无标题）",
            (data.get("description") or "").strip(),
            (data.get("url") or "").strip(),
            tags_json,
            source_type,
            (data.get("origin_id") or "").strip(),
            doc_type,
            (data.get("author") or "").strip(),
            (data.get("todo_id") or "").strip(),
            (data.get("goal_id") or "").strip(),
            link_conf,
            external_id,
            (data.get("published_at") or "").strip(),
            (data.get("feishu_export_token") or "").strip(),
            (data.get("feishu_modified_at") or "").strip(),
            data.get("created_at") or now,
            now,
        ),
    )
    conn.commit()
    if index:
        try:
            enrich_kb_item(conn, item_id, reindex=not (data.get("description") or "").strip())
        except Exception as e:
            logger.warning("kb index on upsert failed %s: %s", item_id, e)
    return get_kb_item(conn, item_id) or {}


def get_kb_item(conn: sqlite3.Connection, item_id: str) -> Optional[dict[str, Any]]:
    ensure_kb_tables(conn)
    conn.row_factory = sqlite3.Row
    row = conn.execute("SELECT * FROM kb_items WHERE id=?", (item_id,)).fetchone()
    if not row:
        return None
    item = row_to_dict(row)
    return enrich_kb_display(conn, [item])[0]


def find_kb_by_external(conn: sqlite3.Connection, external_id: str) -> Optional[dict[str, Any]]:
    if not external_id:
        return None
    ensure_kb_tables(conn)
    conn.row_factory = sqlite3.Row
    row = conn.execute(
        "SELECT * FROM kb_items WHERE external_id=?", (external_id.strip(),)
    ).fetchone()
    return row_to_dict(row) if row else None


KB_LIST_COLUMNS = """
    id, title, description, url, tags, source_type, origin_id, doc_type, author,
    todo_id, goal_id, link_confidence, external_id, published_at,
    feishu_export_token, feishu_modified_at,
    embedding_model, created_at, updated_at
"""

KB_PAGE_SIZES = (10, 30, 50)
KB_DEFAULT_PAGE_SIZE = 10


def _norm_kb_page(page: int = 1, page_size: int = KB_DEFAULT_PAGE_SIZE) -> tuple[int, int, int]:
    """Return (page, page_size, offset); page_size snaps to 10/30/50."""
    p = max(1, int(page or 1))
    ps = int(page_size or KB_DEFAULT_PAGE_SIZE)
    if ps not in KB_PAGE_SIZES:
        ps = min(KB_PAGE_SIZES, key=lambda x: abs(x - ps))
    return p, ps, (p - 1) * ps


def count_kb_items(
    conn: sqlite3.Connection, *, source_type: str = "", category: str = ""
) -> int:
    ensure_kb_tables(conn)
    sql = "SELECT COUNT(*) FROM kb_items WHERE 1=1"
    params: list[Any] = []
    cat = _resolve_list_category(category=category, source_type=source_type)
    if cat:
        extra, extra_params = _category_where(cat)
        sql += extra
        params.extend(extra_params)
    elif source_type:
        sql += " AND source_type=?"
        params.append(source_type.strip())
    row = conn.execute(sql, params).fetchone()
    return int(row[0]) if row else 0


def list_kb_items(
    conn: sqlite3.Connection,
    *,
    source_type: str = "",
    category: str = "",
    limit: int = 200,
    page: int = 0,
    page_size: int = 0,
) -> list[dict[str, Any]] | dict[str, Any]:
    ensure_kb_tables(conn)
    cat = _resolve_list_category(category=category, source_type=source_type)
    use_page = page > 0 or page_size > 0
    if use_page:
        p, ps, offset = _norm_kb_page(page or 1, page_size or KB_DEFAULT_PAGE_SIZE)
        total = count_kb_items(conn, source_type=source_type if not cat else "", category=cat or category)
        sql = f"SELECT {KB_LIST_COLUMNS} FROM kb_items WHERE 1=1"
        params: list[Any] = []
        if cat:
            extra, extra_params = _category_where(cat)
            sql += extra
            params.extend(extra_params)
        elif source_type:
            sql += " AND source_type=?"
            params.append(source_type.strip())
        sql += " ORDER BY created_at DESC LIMIT ? OFFSET ?"
        params.extend([ps, offset])
        conn.row_factory = sqlite3.Row
        items = enrich_kb_display(
            conn, [row_to_dict(r) for r in conn.execute(sql, params).fetchall()]
        )
        return {"items": items, "total": total, "page": p, "page_size": ps}

    sql = f"SELECT {KB_LIST_COLUMNS} FROM kb_items WHERE 1=1"
    params = []
    if cat:
        extra, extra_params = _category_where(cat)
        sql += extra
        params.extend(extra_params)
    elif source_type:
        sql += " AND source_type=?"
        params.append(source_type.strip())
    sql += " ORDER BY created_at DESC LIMIT ?"
    params.append(max(1, min(limit, 500)))
    conn.row_factory = sqlite3.Row
    items = [row_to_dict(r) for r in conn.execute(sql, params).fetchall()]
    return enrich_kb_display(conn, items)


def list_kb_items_grouped(
    conn: sqlite3.Connection,
    *,
    per_category: int = 4,
) -> dict[str, Any]:
    """First-screen load: fetch per_category items for each display bucket."""
    per = max(1, min(int(per_category or 4), 50))
    categories: dict[str, dict[str, Any]] = {}
    conn.row_factory = sqlite3.Row
    for cat in KB_DISPLAY_CATEGORIES:
        total = count_kb_items(conn, category=cat)
        sql = f"SELECT {KB_LIST_COLUMNS} FROM kb_items WHERE 1=1"
        extra, extra_params = _category_where(cat)
        sql += extra + " ORDER BY created_at DESC LIMIT ?"
        rows = conn.execute(sql, (*extra_params, per)).fetchall()
        items = enrich_kb_display(conn, [row_to_dict(r) for r in rows])
        categories[cat] = {
            "items": items,
            "total": total,
            "page": 1,
            "page_size": per,
            "has_more": total > len(items),
        }
    flat: list[dict[str, Any]] = []
    for cat in KB_DISPLAY_CATEGORIES:
        flat.extend(categories[cat]["items"])
    return {
        "grouped": True,
        "per_category": per,
        "categories": categories,
        "items": flat,
        "total": sum(categories[c]["total"] for c in KB_DISPLAY_CATEGORIES),
    }


def _keyword_match_score(
    query: str, title: str, description: str, tags: list[str]
) -> float:
    """0~1 keyword relevance — boosts exact token hits (incl. English in CN text)."""
    q = query.strip().lower()
    if not q:
        return 0.0
    title_l = (title or "").lower()
    desc_l = (description or "").lower()
    tags_l = " ".join(tags).lower()
    full = f"{title_l} {desc_l} {tags_l}"
    if q in title_l:
        return 1.0
    if q in desc_l or q in tags_l:
        return 0.85
    if q in full:
        return 0.7
    terms = [t for t in q.split() if len(t) >= 2]
    if not terms:
        return 0.0
    hits = sum(1 for t in terms if t in full)
    return 0.5 * (hits / len(terms))


def _hybrid_score(vector_sim: float, keyword_score: float) -> float:
    """Blend vector + keyword; keyword dominates for short / entity queries."""
    if keyword_score >= 0.5:
        return vector_sim * 0.35 + keyword_score * 0.65
    return vector_sim * 0.55 + keyword_score * 0.45


def _fts_fallback_search(
    conn: sqlite3.Connection,
    query: str,
    *,
    limit: int = 0,
    offset: int = 0,
    source_type: str = "",
    category: str = "",
) -> tuple[list[dict[str, Any]], int]:
    """Keyword fallback when embedding API unavailable."""
    q_lower = query.strip().lower()
    if not q_lower:
        return [], 0
    conn.row_factory = sqlite3.Row
    sql = "SELECT * FROM kb_items WHERE 1=1"
    params: list[Any] = []
    cat = _resolve_list_category(category=category, source_type=source_type)
    if cat:
        extra, extra_params = _category_where(cat)
        sql += extra
        params.extend(extra_params)
    elif source_type:
        sql += " AND source_type=?"
        params.append(source_type.strip())
    rows = conn.execute(sql, params).fetchall()
    scored: list[tuple[float, sqlite3.Row]] = []
    for row in rows:
        title = row["title"] or ""
        desc = row["description"] or ""
        tags = _tags_from_json(row["tags"] or "[]")
        kw = _keyword_match_score(query, title, desc, tags)
        if kw <= 0:
            continue
        scored.append((kw * 10.0, row))
    scored.sort(key=lambda x: x[0], reverse=True)
    total = len(scored)
    end = offset + limit if limit > 0 else total
    out = []
    for score, row in scored[offset:end]:
        d = row_to_dict(row)
        d["score"] = round(score, 4)
        d["search_mode"] = "keyword"
        out.append(d)
    return enrich_kb_display(conn, out), total


def search_kb_items(
    conn: sqlite3.Connection,
    query: str,
    *,
    limit: int = 0,
    page: int = 1,
    page_size: int = KB_DEFAULT_PAGE_SIZE,
    source_type: str = "",
    category: str = "",
) -> dict[str, Any]:
    """Unified search — vector when embedding configured, else keyword."""
    ensure_kb_tables(conn)
    q = (query or "").strip()
    p, ps, offset = _norm_kb_page(page, page_size)
    if limit > 0 and page_size == KB_DEFAULT_PAGE_SIZE and page == 1:
        ps = min(KB_PAGE_SIZES, key=lambda x: abs(x - limit))
        offset = 0
    cat = _resolve_list_category(category=category, source_type=source_type)

    if not q:
        listed = list_kb_items(
            conn, source_type=source_type, category=category, page=p, page_size=ps
        )
        if isinstance(listed, dict):
            listed["query"] = ""
            listed["search_mode"] = "list"
            return listed
        return {"query": "", "search_mode": "list", "items": listed, "total": len(listed), "page": 1, "page_size": ps}

    def _page_result(items: list[dict], total: int, mode: str, **extra: Any) -> dict[str, Any]:
        return {
            "query": q,
            "search_mode": mode,
            "items": items,
            "total": total,
            "page": p,
            "page_size": ps,
            **extra,
        }

    if not embedding_client.embedding_configured():
        items, total = _fts_fallback_search(
            conn, q, limit=ps, offset=offset, source_type=source_type, category=category
        )
        return _page_result(items, total, "keyword")

    try:
        q_vec, _ = embedding_client.embed_text(q)
    except Exception as e:
        logger.warning("query embedding failed, fallback keyword: %s", e)
        items, total = _fts_fallback_search(
            conn, q, limit=ps, offset=offset, source_type=source_type, category=category
        )
        return _page_result(items, total, "keyword", error=str(e))

    conn.row_factory = sqlite3.Row
    sql = "SELECT * FROM kb_items WHERE embedding IS NOT NULL"
    params: list[Any] = []
    if cat:
        extra, extra_params = _category_where(cat)
        sql += extra
        params.extend(extra_params)
    elif source_type:
        sql += " AND source_type=?"
        params.append(source_type.strip())
    rows = conn.execute(sql, params).fetchall()

    scored: list[tuple[float, float, float, sqlite3.Row]] = []
    for row in rows:
        vec = embedding_client.unpack_embedding(row["embedding"])
        if not vec:
            continue
        sim = embedding_client.cosine_similarity(q_vec, vec)
        tags = _tags_from_json(row["tags"] or "[]")
        kw = _keyword_match_score(q, row["title"] or "", row["description"] or "", tags)
        combined = _hybrid_score(sim, kw)
        if kw < 0.1 and combined < 0.38:
            continue
        if combined >= 0.12 or kw >= 0.2:
            scored.append((combined, sim, kw, row))

    scored.sort(key=lambda x: x[0], reverse=True)
    total = len(scored)
    items = []
    for combined, sim, kw, row in scored[offset : offset + ps]:
        d = row_to_dict(row)
        d["score"] = round(combined, 4)
        d["vector_score"] = round(sim, 4)
        d["keyword_score"] = round(kw, 4)
        d["search_mode"] = "hybrid" if kw >= 0.2 else "vector"
        items.append(d)

    if not items and offset == 0:
        items, total = _fts_fallback_search(
            conn, q, limit=ps, offset=0, source_type=source_type, category=category
        )
        return _page_result(items, total, "keyword", note="no vector hits")

    items = enrich_kb_display(conn, items)
    return _page_result(items, total, "hybrid")


def patch_kb_item(conn: sqlite3.Connection, item_id: str, fields: dict[str, Any]) -> Optional[dict[str, Any]]:
    ensure_kb_tables(conn)
    existing = get_kb_item(conn, item_id)
    if not existing:
        return None
    editable = set(kb_editable_fields(existing.get("source_type") or "manual"))
    allowed = {
        "title",
        "description",
        "url",
        "tags",
        "todo_id",
        "goal_id",
        "author",
        "doc_type",
        "link_confidence",
    }
    updates = {k: v for k, v in fields.items() if k in allowed and k in editable}
    if not updates:
        return existing
    if "tags" in updates:
        updates["tags"] = _tags_to_json(updates["tags"])
    if "doc_type" in updates and updates["doc_type"] not in KB_DOC_TYPES:
        updates.pop("doc_type")
    updates["updated_at"] = _now_iso()
    sets = ", ".join(f"{k}=?" for k in updates)
    conn.execute(f"UPDATE kb_items SET {sets} WHERE id=?", (*updates.values(), item_id))
    conn.commit()
    reindex = any(k in updates for k in ("title", "description", "tags"))
    if reindex:
        enrich_kb_item(conn, item_id, reindex=True)
    return get_kb_item(conn, item_id)


def delete_kb_item(conn: sqlite3.Connection, item_id: str) -> bool:
    ensure_kb_tables(conn)
    cur = conn.execute("DELETE FROM kb_items WHERE id=?", (item_id,))
    conn.commit()
    return cur.rowcount > 0


def kb_stats(conn: sqlite3.Connection) -> dict[str, Any]:
    ensure_kb_tables(conn)
    total = conn.execute("SELECT COUNT(*) FROM kb_items").fetchone()[0]
    by_source: dict[str, int] = {}
    for row in conn.execute(
        "SELECT source_type, COUNT(*) AS c FROM kb_items GROUP BY source_type"
    ):
        by_source[row[0]] = row[1]
    by_category: dict[str, int] = {k: 0 for k in KB_DISPLAY_CATEGORIES}
    for row in conn.execute(
        f"""
        SELECT
            CASE
                WHEN source_type != 'feishu_doc' THEN 'external'
                WHEN {_FEISHU_WIKI_SQL.strip()} THEN 'feishu_wiki'
                ELSE 'feishu_cloud'
            END AS cat,
            COUNT(*) AS c
        FROM kb_items
        GROUP BY cat
        """
    ):
        by_category[row[0]] = row[1]
    embedded = conn.execute(
        "SELECT COUNT(*) FROM kb_items WHERE embedding IS NOT NULL"
    ).fetchone()[0]
    mode = embedding_client.embedding_mode_fast()
    return {
        "total": total,
        "embedded": embedded,
        "by_source": by_source,
        "by_category": by_category,
        "embedding_mode": mode,
        "embedding_configured": embedding_client.embedding_configured(),
    }


def intel_external_id(intel_id: str) -> str:
    return f"intel:{intel_id.strip()}"


def get_intel_kb_link(conn: sqlite3.Connection, intel_id: str) -> dict[str, Any]:
    """Whether an intel item has been promoted to the knowledge base."""
    ensure_kb_tables(conn)
    ext = intel_external_id(intel_id)
    item = find_kb_by_external(conn, ext)
    if not item:
        return {"linked": False}
    cat = kb_display_category(item)
    feishu_url = ""
    export_token = (item.get("feishu_export_token") or "").strip()
    if export_token:
        import feishu_doc_client

        feishu_url = feishu_doc_client.build_doc_url("docx", export_token)
    return {
        "linked": True,
        "item_id": item.get("id"),
        "display_category": cat,
        "display_category_label": KB_DISPLAY_CATEGORY_LABELS.get(cat, cat),
        "feishu_export_url": feishu_url,
    }


def promote_intel_to_kb(
    conn: sqlite3.Connection,
    intel_id: str,
    *,
    destination: str = "local",
    folder_token: str = "",
    feishu_user_token: str = "",
) -> dict[str, Any]:
    import intel_client

    intel_client.ensure_intel_tables(conn)
    intel = intel_client.get_intel_item(conn, intel_id)
    if not intel:
        raise LookupError("intel item not found")

    dest = (destination or "local").strip().lower()
    if dest not in ("local", "feishu_doc"):
        raise ValueError("destination must be local or feishu_doc")

    ext = intel_external_id(intel_id)
    existing = find_kb_by_external(conn, ext)
    created = False
    if existing:
        item = existing
    else:
        tier_tag = intel_client.INTEL_TIER_LABELS.get(intel.get("tier") or "", "")
        tags = [tier_tag] if tier_tag else []
        if intel.get("source_name"):
            tags.append(intel["source_name"])

        url = (intel.get("source_url") or "").strip()
        title = intel.get("title") or "（无标题）"
        item = upsert_kb_item(
            conn,
            {
                "title": title,
                "description": (intel.get("summary") or "").strip(),
                "url": url,
                "tags": tags,
                "source_type": "intel",
                "origin_id": intel_id,
                "doc_type": infer_doc_type(url, title),
                "todo_id": (intel.get("todo_id") or "").strip(),
                "goal_id": (intel.get("goal_id") or "").strip(),
                "link_confidence": (intel.get("link_confidence") or "none").strip(),
                "external_id": ext,
                "published_at": (intel.get("published_at") or intel.get("fetched_at") or "").strip(),
            },
            index=True,
        )
        created = True

    feishu_export: dict[str, Any] | None = None
    if dest == "feishu_doc":
        if not feishu_user_token:
            raise ValueError("Feishu OAuth not configured")
        import feishu_doc_client

        export_token = (item.get("feishu_export_token") or "").strip()
        if export_token:
            feishu_export = {
                "skipped": True,
                "url": feishu_doc_client.build_doc_url("docx", export_token),
                "message": "该条目已同步过飞书云文档",
            }
        else:
            feishu_export = feishu_doc_client.export_kb_to_feishu(
                conn,
                feishu_user_token,
                item["id"],
                (folder_token or "").strip(),
            )
            item = get_kb_item(conn, item["id"]) or item

    cat = kb_display_category(item)
    import intel_client

    intel_client.delete_intel_item(conn, intel_id)
    return {
        "created": created,
        "destination": dest,
        "display_category": cat,
        "display_category_label": KB_DISPLAY_CATEGORY_LABELS.get(cat, cat),
        "item": item,
        "feishu_export": feishu_export,
        "intel_removed": True,
    }
