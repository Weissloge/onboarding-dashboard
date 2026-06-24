"""Hermes WebUI client — native skill invocation (CLI/gateway parity) + streaming chat."""
from __future__ import annotations

import http.cookiejar
import json
import logging
import os
import re
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable, Iterator, Optional
import hashlib
import hmac
from urllib.error import URLError
from urllib.parse import quote, urlencode
from urllib.request import Request

logger = logging.getLogger("onboarding.hermes")

SKILLS_ROOT = Path(__file__).resolve().parent / "skills"
HERMES_BASE_URL = os.environ.get("HERMES_BASE_URL", "http://127.0.0.1:8787").rstrip("/")
HERMES_PASSWORD = os.environ.get("HERMES_PASSWORD", "").strip()

_SKILL_INVALID_CHARS = re.compile(r"[^a-z0-9-]")
_SKILL_MULTI_HYPHEN = re.compile(r"-{2,}")
_FRONTMATTER_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n", re.DOTALL)

_hermes_opener: Optional[Any] = None
_skill_index: Optional[dict[str, Path]] = None


def skill_slug(name: str) -> str:
    slug = (name or "").strip().lower().replace(" ", "-").replace("_", "-")
    slug = _SKILL_INVALID_CHARS.sub("", slug)
    slug = _SKILL_MULTI_HYPHEN.sub("-", slug).strip("-")
    return slug


def _parse_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    m = _FRONTMATTER_RE.match(text)
    if not m:
        return {}, text
    meta: dict[str, Any] = {}
    for line in m.group(1).splitlines():
        if ":" not in line:
            continue
        key, _, val = line.partition(":")
        meta[key.strip()] = val.strip().strip('"').strip("'")
    return meta, text[m.end() :]


def _scan_skill_index() -> dict[str, Path]:
    global _skill_index
    if _skill_index is not None:
        return _skill_index
    index: dict[str, Path] = {}
    if not SKILLS_ROOT.is_dir():
        _skill_index = index
        return index
    for skill_md in SKILLS_ROOT.rglob("SKILL.md"):
        try:
            raw = skill_md.read_text(encoding="utf-8")
        except OSError:
            continue
        fm, _ = _parse_frontmatter(raw)
        names = {
            skill_slug(skill_md.parent.name),
            skill_slug(fm.get("name") or ""),
        }
        for key in names:
            if key:
                index[key] = skill_md
    _skill_index = index
    return index


def resolve_skill_path(skill_identifier: str) -> Optional[Path]:
    ident = skill_slug(skill_identifier)
    if not ident:
        return None
    index = _scan_skill_index()
    if ident in index:
        return index[ident]
    nested = SKILLS_ROOT / ident / "SKILL.md"
    if nested.is_file():
        return nested
    return None


def load_skill(skill_identifier: str) -> Optional[tuple[str, str, Path]]:
    path = resolve_skill_path(skill_identifier)
    if not path:
        return None
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError:
        return None
    fm, body = _parse_frontmatter(raw)
    display = str(fm.get("name") or path.parent.name)
    content = body.strip() or raw.strip()
    return display, content, path.parent


def build_skill_invocation_message(
    skill_identifier: str,
    user_instruction: str = "",
    *,
    runtime_note: str = "",
) -> Optional[str]:
    """Slash 引用 skill — 正文由 Hermes skills 目录加载，不嵌入本地 SKILL.md。"""
    slug = skill_slug(skill_identifier)
    if not slug:
        logger.warning("invalid skill identifier: %s", skill_identifier)
        return None
    parts = [format_skill_command(skill_identifier, user_instruction)]
    if runtime_note.strip():
        parts.append(f"[Runtime note: {runtime_note.strip()}]")
    return "\n".join(parts)


def format_skill_command(skill_identifier: str, user_instruction: str = "") -> str:
    """User-visible slash command + args (for logs/UI); Hermes gets expanded message."""
    slug = skill_slug(skill_identifier)
    instr = (user_instruction or "").strip()
    return f"/{slug}" + (f" {instr}" if instr else "")


def respond_clarify(
    session_id: str,
    response: str,
) -> bool:
    """Proxy Hermes clarify respond for headless background jobs."""
    try:
        http_json(
            "POST",
            f"{HERMES_BASE_URL}/api/clarify/respond",
            {"session_id": session_id, "response": response},
            timeout=30,
        )
        return True
    except Exception as e:
        logger.warning("hermes clarify respond failed: %s", e)
        return False


def respond_approval(
    session_id: str,
    choice: str,
    *,
    approval_id: str = "",
) -> dict[str, Any]:
    """Proxy Hermes WebUI approval respond (Allow/Deny while agent blocked)."""
    body: dict[str, Any] = {
        "session_id": session_id,
        "choice": (choice or "").strip().lower(),
    }
    if approval_id:
        body["approval_id"] = approval_id
    try:
        return http_json(
            "POST",
            f"{HERMES_BASE_URL}/api/approval/respond",
            body,
            timeout=30,
        )
    except Exception as e:
        logger.warning("hermes approval respond failed: %s", e)
        return {"ok": False, "error": str(e)}


def maybe_notify_hermes_blocked(answer: str, context: str) -> Optional[str]:
    """If answer looks like an approval block, Feishu-alert operator. Returns reason."""
    try:
        import feishu_notify
    except ImportError:
        feishu_notify = None  # type: ignore
    if not answer or not feishu_notify:
        return None
    reason = feishu_notify.extract_blocked_message(answer)
    if reason:
        feishu_notify.notify_hermes_blocked(context, reason)
    return reason


def _hermes_headers(*, accept: str = "application/json") -> dict[str, str]:
    return {"Content-Type": "application/json", "Accept": accept, "Origin": HERMES_BASE_URL}


def get_session_messages(session_id: str, *, limit: int = 80) -> list[dict[str, Any]]:
    """Fetch Hermes session messages (for stale-session checks)."""
    if not session_id:
        return []
    try:
        url = (
            f"{HERMES_BASE_URL}/api/session?session_id={session_id}"
            f"&messages=1&limit={max(1, min(limit, 200))}"
        )
        data = http_json("GET", url, timeout=60)
    except Exception as e:
        logger.warning("hermes get session failed: %s", e)
        return []
    session = data.get("session") if isinstance(data.get("session"), dict) else data
    msgs = session.get("messages") if isinstance(session, dict) else None
    return msgs if isinstance(msgs, list) else []


def get_session_status(session_id: str) -> dict[str, Any]:
    """Session metadata without full message bodies."""
    if not session_id:
        return {}
    try:
        url = f"{HERMES_BASE_URL}/api/session?session_id={session_id}&messages=0"
        data = http_json("GET", url, timeout=30)
    except Exception as e:
        logger.warning("hermes get session status failed: %s", e)
        return {}
    session = data.get("session") if isinstance(data.get("session"), dict) else data
    return session if isinstance(session, dict) else {}


def _assistant_content_from_message(msg: dict[str, Any]) -> str:
    if not isinstance(msg, dict) or msg.get("role") != "assistant":
        return ""
    content = msg.get("content")
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts: list[str] = []
        for part in content:
            if isinstance(part, dict):
                text = part.get("text")
                if isinstance(text, str) and text.strip():
                    parts.append(text)
        return "".join(parts).strip()
    return ""


def _last_assistant_content(messages: list[dict[str, Any]]) -> str:
    for msg in reversed(messages):
        text = _assistant_content_from_message(msg)
        if text:
            return text
    return ""


def fetch_approval_pending(session_id: str) -> dict[str, Any]:
    if not session_id:
        return {"pending": None, "pending_count": 0}
    try:
        url = (
            f"{HERMES_BASE_URL}/api/approval/pending"
            f"?session_id={quote(session_id)}"
        )
        data = http_json("GET", url, timeout=15)
        return data if isinstance(data, dict) else {"pending": None, "pending_count": 0}
    except Exception as e:
        logger.debug("hermes approval pending failed: %s", e)
        return {"pending": None, "pending_count": 0}


def fetch_clarify_pending(session_id: str) -> dict[str, Any]:
    if not session_id:
        return {"pending": None}
    try:
        url = (
            f"{HERMES_BASE_URL}/api/clarify/pending"
            f"?session_id={quote(session_id)}"
        )
        data = http_json("GET", url, timeout=15)
        return data if isinstance(data, dict) else {"pending": None}
    except Exception as e:
        logger.debug("hermes clarify pending failed: %s", e)
        return {"pending": None}


def _headless_drain_pending(session_id: str, context: str) -> None:
    if not session_id or not context:
        return
    import hermes_headless_guard

    hermes_headless_guard.drain_pending_interactions(
        session_id,
        context=context,
        respond_approval=respond_approval,
        respond_clarify=respond_clarify,
        fetch_approval_pending=fetch_approval_pending,
        fetch_clarify_pending=fetch_clarify_pending,
    )


_HEADLESS_DRAIN_INTERVAL_SEC = 0.35


def _headless_drain_loop(
    session_id: str,
    context: str,
    stop: threading.Event,
    *,
    interval: float = _HEADLESS_DRAIN_INTERVAL_SEC,
) -> None:
    """Poll pending approval/clarify while SSE read blocks on a long tool wait."""
    while not stop.wait(interval):
        try:
            _headless_drain_pending(session_id, context)
        except Exception as exc:
            logger.debug("headless drain loop: %s", exc)


def _wait_headless_turn_complete(session_id: str, deadline: float, *, context: str = "") -> None:
    """Poll until Hermes finishes multi-tool turns; drain pending approval/clarify each tick."""
    while time.time() < deadline:
        _headless_drain_pending(session_id, context)
        status = get_session_status(session_id)
        if not status:
            return
        if not status.get("active_stream_id") and not status.get("pending_user_message"):
            return
        time.sleep(0.4)


def _finalize_headless_answer(
    session_id: str,
    streamed: str,
    deadline: float,
    *,
    context: str = "",
) -> str:
    """Prefer persisted assistant message over partial SSE tokens."""
    _wait_headless_turn_complete(session_id, deadline, context=context)
    _headless_drain_pending(session_id, context)
    session_text = _last_assistant_content(get_session_messages(session_id))
    if not session_text:
        return streamed or ""
    streamed = streamed or ""
    if (
        len(session_text) > len(streamed)
        or (
            '"should_auto_reply"' in session_text
            and '"should_auto_reply"' not in streamed
        )
    ):
        return session_text
    return streamed or session_text


def session_alive(session_id: str) -> bool:
    try:
        url = f"{HERMES_BASE_URL}/api/session?session_id={session_id}&messages=0"
        http_json("GET", url, timeout=30)
        return True
    except Exception:
        return False


def _hermes_opener_instance():
    global _hermes_opener
    if _hermes_opener is not None:
        return _hermes_opener
    import urllib.request

    cj = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
    if HERMES_PASSWORD:
        login_req = Request(
            f"{HERMES_BASE_URL}/api/auth/login",
            data=json.dumps({"password": HERMES_PASSWORD}).encode(),
            headers=_hermes_headers(),
            method="POST",
        )
        try:
            with opener.open(login_req, timeout=30) as resp:
                resp.read()
        except URLError as e:
            logger.warning("hermes login failed: %s", e)
    _hermes_opener = opener
    return opener


def http_json(
    method: str,
    url: str,
    body: Optional[dict] = None,
    *,
    accept: str = "application/json",
    timeout: int = 120,
) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    req = Request(url, data=data, headers=_hermes_headers(accept=accept), method=method)
    with _hermes_opener_instance().open(req, timeout=timeout) as resp:
        return json.loads(resp.read())


def read_native_sse_tokens(raw: bytes) -> str:
    final = ""
    event = ""
    for line in raw.decode("utf-8", errors="replace").splitlines():
        if line.startswith("event:"):
            event = line[6:].strip()
            continue
        if not line.startswith("data:"):
            continue
        payload = line[5:].strip()
        if not payload:
            continue
        try:
            data = json.loads(payload)
        except json.JSONDecodeError:
            continue
        if event == "token":
            final += str(data.get("text") or "")
        elif event in ("done", "complete"):
            break
    return final


def iter_native_sse(raw: bytes) -> Iterator[tuple[str, dict]]:
    event = ""
    for line in raw.decode("utf-8", errors="replace").splitlines():
        if line.startswith("event:"):
            event = line[6:].strip()
            continue
        if not line.startswith("data:"):
            continue
        payload = line[5:].strip()
        if not payload:
            continue
        try:
            data = json.loads(payload)
        except json.JSONDecodeError:
            continue
        yield event, data


def extract_session_id(created: dict) -> Optional[str]:
    session = created.get("session")
    if isinstance(session, dict):
        sid = session.get("session_id") or session.get("id")
        if sid:
            return str(sid)
    sid = created.get("session_id") or created.get("id")
    return str(sid) if sid else None


def background_session_title(skill_identifier: str) -> str:
    """Unique title for ephemeral onboarding background jobs (cron / invoke_skill)."""
    from datetime import datetime, timezone

    slug = skill_slug(skill_identifier)
    if slug.startswith("onboarding-"):
        slug = slug[len("onboarding-") :]
    ts = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    return f"onboarding:{slug}@{ts}"[:80]


def rename_session(session_id: str, title: str) -> bool:
    """Hermes /api/session/new ignores title — set via rename after create."""
    try:
        http_json(
            "POST",
            f"{HERMES_BASE_URL}/api/session/rename",
            {"session_id": session_id, "title": (title or "").strip()[:80] or "Untitled"},
            timeout=30,
        )
        return True
    except Exception as e:
        logger.warning("hermes rename session failed (%s): %s", session_id[:12], e)
        return False


def new_session(*, title: str = "onboarding") -> Optional[str]:
    created = http_json("POST", f"{HERMES_BASE_URL}/api/session/new", {})
    sid = extract_session_id(created)
    if sid and title and title.strip() and title.strip() != "onboarding":
        rename_session(sid, title)
    return sid


def delete_session(session_id: str) -> bool:
    try:
        http_json("POST", f"{HERMES_BASE_URL}/api/session/delete", {"session_id": session_id})
        return True
    except Exception as e:
        logger.warning("hermes delete session failed (%s): %s", session_id[:12], e)
        return False


def list_sessions() -> list[dict[str, Any]]:
    data = http_json("GET", f"{HERMES_BASE_URL}/api/sessions", timeout=30)
    sessions = data.get("sessions") if isinstance(data, dict) else None
    return sessions if isinstance(sessions, list) else []


def purge_ephemeral_onboarding_sessions(
    *,
    skill_contains: str = "",
    keep_assistant: bool = True,
) -> dict[str, int]:
    """Delete temporary onboarding:*@* Hermes sessions left by headless jobs."""
    deleted = 0
    failed = 0
    for session in list_sessions():
        if not isinstance(session, dict):
            continue
        title = (session.get("title") or "").strip()
        sid = session.get("session_id")
        if not sid or not title.startswith("onboarding:"):
            continue
        if keep_assistant and title.startswith("onboarding-assistant"):
            continue
        if "@" not in title:
            continue
        if skill_contains and skill_contains not in title:
            continue
        if delete_session(str(sid)):
            deleted += 1
        else:
            failed += 1
    return {"deleted": deleted, "failed": failed}


def _consume_sse_stream(
    resp,
    *,
    session_id: str,
    deadline_sec: int,
    auto_approve: bool,
    context: str,
) -> str:
    """Read SSE incrementally; auto-respond approval/clarify via hermes_headless_guard."""
    import hermes_headless_guard

    buffer = b""
    event = ""
    final = ""
    deadline = time.time() + deadline_sec
    stop_drain = threading.Event()
    drain_thread: Optional[threading.Thread] = None
    if auto_approve:
        drain_thread = threading.Thread(
            target=_headless_drain_loop,
            args=(session_id, context, stop_drain),
            daemon=True,
            name=f"headless-drain-{session_id[:8]}",
        )
        drain_thread.start()
    try:
        while time.time() < deadline:
            try:
                chunk = resp.read(4096)
                if not chunk:
                    if not buffer:
                        break
            except Exception:
                break
            if chunk:
                buffer += chunk
            while b"\n" in buffer:
                line, buffer = buffer.split(b"\n", 1)
                line_s = line.decode("utf-8", errors="replace").rstrip("\r")
                if line_s.startswith("event:"):
                    event = line_s[6:].strip()
                    continue
                if not line_s.startswith("data:"):
                    continue
                payload = line_s[5:].strip()
                if not payload:
                    continue
                try:
                    data = json.loads(payload)
                except json.JSONDecodeError:
                    continue

                if event == "token":
                    final += str(data.get("text") or "")
                elif event in ("approval", "clarify") and auto_approve:
                    hermes_headless_guard.handle_sse_event(
                        event,
                        data if isinstance(data, dict) else {},
                        session_id=session_id,
                        context=context,
                        respond_approval=respond_approval,
                        respond_clarify=respond_clarify,
                    )
                elif event in ("done", "complete"):
                    # Multi-tool turns may emit done before the HTTP stream closes.
                    # Keep draining; session history has the full assistant reply.
                    if isinstance(data, dict):
                        session = data.get("session")
                        if isinstance(session, dict):
                            session_final = _last_assistant_content(
                                session.get("messages") or []
                            )
                            if session_final and len(session_final) >= len(final):
                                final = session_final

            if not chunk:
                text = buffer.decode("utf-8", errors="replace")
                if "event: done" in text or "event:complete" in text:
                    break
    finally:
        if drain_thread is not None:
            stop_drain.set()
            drain_thread.join(timeout=2.0)
        if auto_approve:
            _headless_drain_pending(session_id, context)
    return final


def _read_sse_with_deadline(resp, deadline_sec: int) -> bytes:
    chunks: list[bytes] = []
    deadline = time.time() + deadline_sec
    while time.time() < deadline:
        try:
            chunk = resp.read(8192)
            if not chunk:
                break
            chunks.append(chunk)
            text = b"".join(chunks).decode("utf-8", errors="replace")
            if "event: done" in text or "event:complete" in text:
                break
            if '"type":"complete"' in text or '"type": "complete"' in text:
                break
        except Exception:
            break
    return b"".join(chunks)


def chat_once(
    message: str,
    *,
    session_id: Optional[str] = None,
    timeout: int = 180,
    prefer_stream: bool = False,
    auto_approve: Optional[bool] = None,
    context: str = "hermes",
) -> tuple[str, Optional[str]]:
    """Send one message; return (answer, session_id). Creates session if needed."""
    import hermes_headless_guard

    if auto_approve is None:
        auto_approve = hermes_headless_guard.guard_enabled()
    sid = session_id
    owned = False
    if not sid:
        sid = new_session()
        owned = True
    if not sid:
        return "", None
    stream_deadline = time.time() + max(1, timeout)
    try:
        if prefer_stream or timeout > 120:
            started = http_json(
                "POST",
                f"{HERMES_BASE_URL}/api/chat/start",
                {"session_id": sid, "message": message},
            )
            answer = started.get("answer") or started.get("final_response") or ""
            stream_id = started.get("stream_id")
            if not answer and stream_id:
                req = Request(
                    f"{HERMES_BASE_URL}/api/chat/stream?stream_id={stream_id}",
                    headers=_hermes_headers(accept="text/event-stream"),
                    method="GET",
                )
                with _hermes_opener_instance().open(req, timeout=timeout) as resp:
                    if auto_approve:
                        answer = _consume_sse_stream(
                            resp,
                            session_id=sid,
                            deadline_sec=timeout,
                            auto_approve=True,
                            context=context,
                        )
                        answer = _finalize_headless_answer(
                            sid, answer or "", stream_deadline, context=context
                        )
                    else:
                        raw = _read_sse_with_deadline(resp, timeout)
                        answer = read_native_sse_tokens(raw)
            if not answer:
                chat = http_json(
                    "POST",
                    f"{HERMES_BASE_URL}/api/chat",
                    {"session_id": sid, "message": message},
                    timeout=min(timeout, 120),
                )
                answer = chat.get("answer") or chat.get("final_response") or ""
        else:
            chat = http_json(
                "POST",
                f"{HERMES_BASE_URL}/api/chat",
                {"session_id": sid, "message": message},
                timeout=timeout,
            )
            answer = chat.get("answer") or chat.get("final_response") or ""
        return answer or "", sid
    except Exception as e:
        logger.warning("hermes chat failed: %s", e)
        return "", sid
    finally:
        if owned and sid:
            delete_session(sid)


def run_headless_skill(
    skill_identifier: str,
    user_instruction: str = "",
    *,
    session_id: Optional[str] = None,
    timeout: int = 180,
    prefer_stream: bool = True,
    runtime_note: str = "",
    auto_approve: Optional[bool] = None,
    context_suffix: str = "",
) -> tuple[str, Optional[str]]:
    """看板后台 Hermes Agent 标准入口 — slash 引用 + hermes_headless_guard。

    适用：cron、分类、资讯、邮件、未来各类自动判断任务。
    不适用：AI 工作助手侧栏（用户手动审批，走 stream_chat_events）。
    """
    message = build_skill_invocation_message(
        skill_identifier, user_instruction, runtime_note=runtime_note
    )
    if not message:
        return "", session_id
    owned = session_id is None
    sid = session_id
    if not sid:
        sid = new_session(title=background_session_title(skill_identifier))
    if not sid:
        return "", None
    ctx = f"skill:{skill_slug(skill_identifier)}"
    if context_suffix.strip():
        ctx = f"{ctx}:{context_suffix.strip()}"
    try:
        answer, sid_out = chat_once(
            message,
            session_id=sid,
            timeout=timeout,
            prefer_stream=prefer_stream,
            auto_approve=True if auto_approve is None else auto_approve,
            context=ctx,
        )
        maybe_notify_hermes_blocked(answer, ctx)
        return answer, None if owned else sid_out
    finally:
        if owned and sid:
            delete_session(sid)


def invoke_skill(
    skill_identifier: str,
    user_instruction: str = "",
    *,
    session_id: Optional[str] = None,
    timeout: int = 180,
    prefer_stream: bool = True,
    runtime_note: str = "",
    auto_approve: Optional[bool] = None,
    context_suffix: str = "",
) -> tuple[str, Optional[str]]:
    """Deprecated alias — use run_headless_skill for new code."""
    return run_headless_skill(
        skill_identifier,
        user_instruction,
        session_id=session_id,
        timeout=timeout,
        prefer_stream=prefer_stream,
        runtime_note=runtime_note,
        auto_approve=auto_approve,
        context_suffix=context_suffix,
    )


def stream_chat(
    message: str,
    *,
    session_id: str,
    timeout: int = 300,
    on_token: Optional[Callable[[str], None]] = None,
) -> str:
    """Stream tokens from Hermes; return full answer."""
    started = http_json(
        "POST",
        f"{HERMES_BASE_URL}/api/chat/start",
        {"session_id": session_id, "message": message},
    )
    answer = started.get("answer") or started.get("final_response") or ""
    stream_id = started.get("stream_id")
    if answer:
        if on_token:
            on_token(answer)
        return answer
    if not stream_id:
        return ""
    req = Request(
        f"{HERMES_BASE_URL}/api/chat/stream?stream_id={stream_id}",
        headers=_hermes_headers(accept="text/event-stream"),
        method="GET",
    )
    full = ""
    with _hermes_opener_instance().open(req, timeout=timeout) as resp:
        buffer = b""
        deadline = time.time() + timeout
        while time.time() < deadline:
            chunk = resp.read(4096)
            if not chunk:
                break
            buffer += chunk
            while b"\n" in buffer:
                line, buffer = buffer.split(b"\n", 1)
                line_s = line.decode("utf-8", errors="replace").strip()
                if not line_s.startswith("data:"):
                    continue
                payload = line_s[5:].strip()
                if not payload:
                    continue
                try:
                    data = json.loads(payload)
                except json.JSONDecodeError:
                    continue
                token = str(data.get("text") or "")
                if token:
                    full += token
                    if on_token:
                        on_token(token)
    return full


def stream_chat_events(
    message: str,
    *,
    session_id: str,
    timeout: int = 300,
) -> Iterator[dict[str, Any]]:
    """Yield SSE-like dicts: {event, data} for assistant proxy."""
    started = http_json(
        "POST",
        f"{HERMES_BASE_URL}/api/chat/start",
        {"session_id": session_id, "message": message},
    )
    answer = started.get("answer") or started.get("final_response") or ""
    if answer:
        yield {"event": "token", "data": {"text": answer}}
        yield {"event": "done", "data": {}}
        return
    stream_id = started.get("stream_id")
    if not stream_id:
        yield {"event": "error", "data": {"message": "Hermes did not return stream_id"}}
        return
    req = Request(
        f"{HERMES_BASE_URL}/api/chat/stream?stream_id={stream_id}",
        headers=_hermes_headers(accept="text/event-stream"),
        method="GET",
    )
    with _hermes_opener_instance().open(req, timeout=timeout) as resp:
        buffer = b""
        event = ""
        deadline = time.time() + timeout
        while time.time() < deadline:
            chunk = resp.read(4096)
            if not chunk:
                break
            buffer += chunk
            while b"\n" in buffer:
                line, buffer = buffer.split(b"\n", 1)
                line_s = line.decode("utf-8", errors="replace").rstrip("\r")
                if line_s.startswith("event:"):
                    event = line_s[6:].strip()
                    continue
                if not line_s.startswith("data:"):
                    continue
                payload = line_s[5:].strip()
                if not payload:
                    continue
                try:
                    data = json.loads(payload)
                except json.JSONDecodeError:
                    continue
                yield {"event": event or "message", "data": data}
                if event in ("done", "complete"):
                    return


def _embed_signing_key() -> bytes:
    raw = (
        os.environ.get("HERMES_EMBED_KEY", "").strip()
        or HERMES_PASSWORD
    )
    return raw.encode("utf-8") if raw else b""


def _embed_public_base() -> str:
    """Browser-facing Hermes base for iframe (same-origin proxy preferred)."""
    explicit = os.environ.get("HERMES_EMBED_PUBLIC_BASE", "").strip()
    if explicit:
        return explicit.rstrip("/")
    public = os.environ.get("ONBOARDING_PUBLIC_URL", "https://your-domain.example.com").strip()
    if public:
        return f"{public.rstrip('/')}/_hermes"
    return HERMES_BASE_URL


def build_embed_url(chat_session_id: str, *, ttl_seconds: int = 600) -> Optional[str]:
    """Signed Hermes WebUI URL for onboarding-dashboard iframe embed."""
    key = _embed_signing_key()
    sid = (chat_session_id or "").strip()
    if not key or not sid:
        return None
    exp = int(time.time()) + max(60, min(ttl_seconds, 3600))
    payload = f"{sid}:{exp}"
    sig = hmac.new(key, payload.encode("utf-8"), hashlib.sha256).hexdigest()
    qs = urlencode({"embed": "1", "sid": sid, "exp": str(exp), "sig": sig})
    return f"{_embed_public_base()}/?{qs}"
