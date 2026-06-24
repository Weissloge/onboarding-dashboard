"""RSS/Atom feed fetcher for intel_sources (Path B — dedicated fetcher)."""
from __future__ import annotations

import hashlib
import logging
import re
import sqlite3
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Optional
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import intel_retention

logger = logging.getLogger("onboarding.intel.feeds")

UA = "Mozilla/5.0 (compatible; OnboardingIntel/1.0)"
ATOM_NS = {"atom": "http://www.w3.org/2005/Atom"}


def _fetch_bytes(url: str, *, timeout: int = 25) -> bytes:
    req = Request(url, headers={"User-Agent": UA})
    with urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _parse_date(text: str) -> Optional[datetime]:
    text = (text or "").strip()
    if not text:
        return None
    try:
        return parsedate_to_datetime(text).astimezone(timezone.utc)
    except (TypeError, ValueError, IndexError):
        pass
    for fmt in (
        "%Y-%m-%dT%H:%M:%SZ",
        "%Y-%m-%dT%H:%M:%S%z",
        "%Y-%m-%dT%H:%M:%S.%fZ",
        "%Y-%m-%d",
    ):
        try:
            dt = datetime.strptime(text.replace("+00:00", "Z"), fmt)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc)
        except ValueError:
            continue
    return None


def _within_retention(dt: Optional[datetime]) -> bool:
    if dt is None:
        return True
    days = intel_retention.retention_days()
    cutoff = datetime.now(timezone.utc).timestamp() - days * 86400
    return dt.timestamp() >= cutoff


def _strip_html(text: str) -> str:
    text = re.sub(r"<[^>]+>", " ", text or "")
    return re.sub(r"\s+", " ", text).strip()


def _external_id(source_id: str, link: str) -> str:
    slug = hashlib.sha256(link.encode()).hexdigest()[:16]
    return f"rss:{source_id}:{slug}"


def _parse_rss(root: ET.Element) -> list[dict[str, str]]:
    items: list[dict[str, str]] = []
    for item in root.findall(".//item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        pub = (item.findtext("pubDate") or item.findtext("date") or "").strip()
        desc = (item.findtext("description") or item.findtext("summary") or "").strip()
        guid = (item.findtext("guid") or link).strip()
        if title and (link or guid):
            items.append(
                {
                    "title": title,
                    "link": link or guid,
                    "published": pub,
                    "description": desc,
                }
            )
    return items


def _parse_atom(root: ET.Element) -> list[dict[str, str]]:
    items: list[dict[str, str]] = []
    for entry in root.findall("atom:entry", ATOM_NS):
        title = (entry.findtext("atom:title", default="", namespaces=ATOM_NS) or "").strip()
        link = ""
        for ln in entry.findall("atom:link", ATOM_NS):
            if ln.get("rel") in (None, "alternate"):
                link = (ln.get("href") or "").strip()
                break
        pub = (
            entry.findtext("atom:published", default="", namespaces=ATOM_NS)
            or entry.findtext("atom:updated", default="", namespaces=ATOM_NS)
            or ""
        ).strip()
        desc = (
            entry.findtext("atom:summary", default="", namespaces=ATOM_NS)
            or entry.findtext("atom:content", default="", namespaces=ATOM_NS)
            or ""
        ).strip()
        if title and link:
            items.append(
                {"title": title, "link": link, "published": pub, "description": desc}
            )
    return items


def parse_feed_xml(data: bytes) -> list[dict[str, str]]:
    root = ET.fromstring(data)
    tag = root.tag.rsplit("}", 1)[-1].lower()
    if tag == "rss":
        return _parse_rss(root)
    if tag == "feed":
        return _parse_atom(root)
    return _parse_rss(root) or _parse_atom(root)


def _known_external_ids(conn: sqlite3.Connection, prefix: str = "rss:") -> set[str]:
    import intel_client

    return {x for x in intel_client.known_intel_external_ids(conn) if x.startswith(prefix)}


def entry_to_candidate(
    entry: dict[str, str],
    *,
    source_row: dict[str, Any],
) -> Optional[dict[str, Any]]:
    cfg = source_row.get("config") or {}
    link = (entry.get("link") or "").strip()
    title = (entry.get("title") or "").strip()
    if not title or not link:
        return None
    pub_dt = _parse_date(entry.get("published") or "")
    if not _within_retention(pub_dt):
        return None
    desc = _strip_html(entry.get("description") or "")
    source_id = source_row.get("id") or "rss"
    ext = _external_id(source_id, link)
    pub_iso = pub_dt.isoformat() if pub_dt else ""
    priority = int(cfg.get("priority") or 3)
    return {
        "tier": source_row.get("tier") or "work",
        "title": title,
        "summary": desc[:280] if desc else "",
        "body": desc or title,
        "source_url": link,
        "source_name": source_row.get("name") or source_id,
        "source_type": "rss" if source_row.get("source_type") == "rss" else "official_site",
        "read_status": "unread",
        "is_focus": priority <= 2,
        "external_id": ext,
        "published_at": pub_iso,
        "suggested_tier": source_row.get("tier") or "work",
        "feed_source_id": source_id,
    }


def collect_from_source(
    conn: sqlite3.Connection,
    source_row: dict[str, Any],
    *,
    known: Optional[set[str]] = None,
    max_new: int = 5,
) -> tuple[list[dict[str, Any]], Optional[str]]:
    import json

    cfg = source_row.get("config")
    if cfg is None:
        cfg = json.loads(source_row.get("config_json") or "{}")
    feed_url = (cfg.get("feed_url") or "").strip()
    feed_urls = [u.strip() for u in (cfg.get("feed_urls") or []) if u and str(u).strip()]
    urls = ([feed_url] if feed_url else []) + feed_urls
    if not urls:
        return [], "no feed_url"

    entries: list[dict[str, str]] = []
    fetch_errors: list[str] = []
    for url in urls:
        try:
            data = _fetch_bytes(url)
            entries.extend(parse_feed_xml(data))
        except (HTTPError, URLError, TimeoutError, OSError) as e:
            fetch_errors.append(f"{url}: {e}")
        except ET.ParseError as e:
            fetch_errors.append(f"{url}: parse {e}")

    if not entries and fetch_errors:
        return [], "; ".join(fetch_errors[:2])

    if known is None:
        known = _known_external_ids(conn)

    candidates: list[dict[str, Any]] = []
    for entry in entries:
        row = dict(source_row)
        row["config"] = cfg
        item = entry_to_candidate(entry, source_row=row)
        if not item or item["external_id"] in known:
            continue
        candidates.append(item)
        known.add(item["external_id"])
        if len(candidates) >= max_new:
            break
    return candidates, None


def collect_new_candidates(conn: sqlite3.Connection) -> dict[str, Any]:
    """Fetch RSS candidates from all enabled sources with feed_url."""
    import json

    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        """
        SELECT * FROM intel_sources
        WHERE enabled=1 AND source_type IN ('rss', 'official_site')
        """
    ).fetchall()

    known = _known_external_ids(conn)
    all_candidates: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    sources_hit = 0

    for row in rows:
        src = dict(row)
        cfg = json.loads(src.get("config_json") or "{}")
        if not cfg.get("feed_url") and not cfg.get("feed_urls"):
            continue
        src["config"] = cfg
        max_new = int(cfg.get("max_new_per_sync") or 3)
        items, err = collect_from_source(conn, src, known=known, max_new=max_new)
        if err:
            errors.append({"source_id": src.get("id", ""), "error": err})
            continue
        if items:
            sources_hit += 1
        all_candidates.extend(items)

    return {
        "candidates": all_candidates,
        "sources_with_feed": sources_hit,
        "errors": errors[:8],
    }
