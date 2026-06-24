"""Conversation round grouping and todo/goal linking (reserved pipeline)."""
from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional

import communication_classifier

logger = logging.getLogger("onboarding.rounds")

ROUND_STATUSES = ("open", "closed")
LINK_CONFIDENCES = ("high", "medium", "low", "none")


@dataclass
class RoundSlice:
    """In-memory round built from ordered messages."""

    initiator_id: str
    messages: list[dict] = field(default_factory=list)
    has_other_reply: bool = False

    @property
    def is_complete(self) -> bool:
        return self.has_other_reply and len(self.messages) >= 2


def group_messages_into_rounds(messages: list[dict]) -> list[RoundSlice]:
    """
    Group chat messages (ascending by received_at) into conversation rounds.

    Rule: starts with initiator; includes others' replies until initiator
    sends again — that next initiator message begins a new round.

    Example: A×3, B×2, A×1 → round1 = 5 messages, round2 starts with last A.
    """
    ordered = sorted(messages, key=lambda m: m.get("received_at") or "")
    rounds: list[RoundSlice] = []
    current: Optional[RoundSlice] = None

    for msg in ordered:
        sender = (msg.get("sender_id") or "").strip() or (msg.get("sender_name") or "")
        if not sender:
            continue
        if current is None:
            current = RoundSlice(initiator_id=sender, messages=[msg])
            continue
        if sender == current.initiator_id:
            if current.has_other_reply:
                rounds.append(current)
                current = RoundSlice(initiator_id=sender, messages=[msg])
            else:
                current.messages.append(msg)
        else:
            current.messages.append(msg)
            current.has_other_reply = True

    if current and current.messages:
        rounds.append(current)
    return rounds


def ensure_conversation_rounds_schema(conn) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS conversation_rounds (
            id TEXT PRIMARY KEY,
            channel TEXT NOT NULL DEFAULT 'feishu',
            chat_id TEXT NOT NULL,
            chat_name TEXT DEFAULT '',
            initiator_sender_id TEXT DEFAULT '',
            initiator_name TEXT DEFAULT '',
            status TEXT NOT NULL DEFAULT 'open'
                CHECK(status IN ('open','closed')),
            has_other_reply INTEGER NOT NULL DEFAULT 0,
            message_count INTEGER NOT NULL DEFAULT 0,
            started_at TEXT NOT NULL,
            ended_at TEXT DEFAULT '',
            purpose TEXT DEFAULT 'unclassified',
            is_high_priority INTEGER NOT NULL DEFAULT 0,
            todo_id TEXT,
            goal_id TEXT,
            link_confidence TEXT DEFAULT 'none',
            link_reason TEXT DEFAULT '',
            prev_round_id TEXT,
            classified_at TEXT DEFAULT '',
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            updated_at TEXT NOT NULL DEFAULT (datetime('now'))
        );
        CREATE INDEX IF NOT EXISTS idx_rounds_chat ON conversation_rounds(chat_id, status);
        CREATE INDEX IF NOT EXISTS idx_rounds_started ON conversation_rounds(started_at);
        """
    )
    cols = {r[1] for r in conn.execute("PRAGMA table_info(communications)")}
    for name, ddl in [
        ("conversation_round_id", "TEXT"),
        ("todo_id", "TEXT"),
        ("goal_id", "TEXT"),
        ("link_confidence", "TEXT DEFAULT 'none'"),
    ]:
        if name not in cols:
            conn.execute(f"ALTER TABLE communications ADD COLUMN {name} {ddl}")
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_comm_round ON communications(conversation_round_id)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_comm_todo ON communications(todo_id)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_comm_goal ON communications(goal_id)"
    )


def _new_round_id() -> str:
    return "r" + uuid.uuid4().hex[:10]


def _get_open_round(conn, chat_id: str) -> Optional[dict]:
    row = conn.execute(
        """
        SELECT * FROM conversation_rounds
        WHERE chat_id=? AND status='open'
        ORDER BY started_at DESC LIMIT 1
        """,
        (chat_id,),
    ).fetchone()
    return dict(row) if row else None


def _prev_closed_round(conn, chat_id: str, before_started_at: str) -> Optional[dict]:
    row = conn.execute(
        """
        SELECT * FROM conversation_rounds
        WHERE chat_id=? AND status='closed' AND started_at < ?
        ORDER BY started_at DESC LIMIT 1
        """,
        (chat_id, before_started_at),
    ).fetchone()
    return dict(row) if row else None


def _round_messages(conn, round_id: str) -> list[dict]:
    rows = conn.execute(
        """
        SELECT id, sender_id, sender_name, body, title, received_at
        FROM communications
        WHERE conversation_round_id=?
        ORDER BY received_at ASC
        """,
        (round_id,),
    ).fetchall()
    return [dict(r) for r in rows]


def _format_round_for_skill(messages: list[dict]) -> list[dict]:
    return [
        {
            "sender": m.get("sender_name") or m.get("sender_id"),
            "text": (m.get("body") or m.get("title") or "")[:500],
            "at": m.get("received_at"),
        }
        for m in messages
    ]


def fetch_link_candidates(conn) -> dict:
    todos = conn.execute(
        """
        SELECT id, title, stage, goal_id, ddl
        FROM todos
        WHERE stage NOT IN ('done', 'abandoned')
        ORDER BY ddl NULLS LAST, title
        LIMIT 80
        """
    ).fetchall()
    goals = conn.execute(
        """
        SELECT id, title, level, status
        FROM goals
        WHERE status='active'
        ORDER BY level, title
        LIMIT 80
        """
    ).fetchall()
    return {
        "todos": [dict(r) for r in todos],
        "goals": [dict(r) for r in goals],
    }


def classify_and_link_round(conn, round_id: str) -> Optional[dict]:
    """Run Hermes skill on a closed round; apply purpose + todo/goal link."""
    row = conn.execute(
        "SELECT * FROM conversation_rounds WHERE id=?", (round_id,)
    ).fetchone()
    if not row:
        return None
    rnd = dict(row)
    current_msgs = _round_messages(conn, round_id)
    if not current_msgs:
        return None

    prev_msgs: list[dict] = []
    prev_round_id = rnd.get("prev_round_id") or ""
    if prev_round_id:
        prev_msgs = _round_messages(conn, prev_round_id)

    candidates = fetch_link_candidates(conn)
    classify_kwargs = dict(
        channel=rnd.get("channel") or "feishu",
        chat_id=rnd.get("chat_id") or "",
        chat_name=rnd.get("chat_name") or "",
        current_round=_format_round_for_skill(current_msgs),
        previous_round=_format_round_for_skill(prev_msgs) if prev_msgs else [],
        candidate_todos=candidates["todos"],
        candidate_goals=candidates["goals"],
        initiator_name=rnd.get("initiator_name") or "",
    )
    try:
        conn.commit()
    except Exception:
        pass
    result = communication_classifier.classify_round(**classify_kwargs)

    todo_id = result.get("todo_id") or None
    goal_id = result.get("goal_id") or None
    if todo_id and not conn.execute("SELECT 1 FROM todos WHERE id=?", (todo_id,)).fetchone():
        todo_id = None
    if goal_id and not conn.execute("SELECT 1 FROM goals WHERE id=?", (goal_id,)).fetchone():
        goal_id = None
    if todo_id:
        goal_id = None  # todo 优先，有 todo 则不挂 goal
    elif not goal_id:
        todo_id = None

    is_high = bool(result.get("is_high_priority"))
    sample = conn.execute(
        "SELECT chat_mode, chat_name FROM communications WHERE conversation_round_id=? LIMIT 1",
        (round_id,),
    ).fetchone()
    chat_mode = (sample["chat_mode"] if sample else "group") or "group"
    chat_name = (sample["chat_name"] if sample else "") or ""
    sender_type = "user"
    if is_high and chat_mode == "p2p":
        conv_type = "high_priority_p2p"
    elif chat_mode == "p2p":
        conv_type = "p2p"
    else:
        conv_type = "group"

    now = datetime.now().isoformat()
    conn.execute(
        """
        UPDATE conversation_rounds SET
            purpose=?, is_high_priority=?, todo_id=?, goal_id=?,
            link_confidence=?, link_reason=?, classified_at=?, updated_at=?
        WHERE id=?
        """,
        (
            result.get("purpose", "unclassified"),
            1 if result.get("is_high_priority") else 0,
            todo_id,
            goal_id,
            result.get("link_confidence") or "none",
            (result.get("link_reason") or result.get("reason") or "")[:200],
            now,
            now,
            round_id,
        ),
    )
    conn.execute(
        """
        UPDATE communications SET
            purpose=?, is_high_priority=?, conv_type=?, todo_id=?, goal_id=?,
            link_confidence=?, classified_at=?, updated_at=?
        WHERE conversation_round_id=?
        """,
        (
            result.get("purpose", "unclassified"),
            1 if is_high else 0,
            conv_type,
            todo_id,
            goal_id,
            result.get("link_confidence") or "none",
            now,
            now,
            round_id,
        ),
    )
    try:
        import memory_capture

        chat_label = rnd.get("chat_name") or rnd.get("chat_id") or round_id
        related_todo = None
        related_goal = None
        if todo_id:
            trow = conn.execute(
                "SELECT * FROM todos WHERE id=?", (todo_id,)
            ).fetchone()
            if trow:
                related_todo = dict(trow)
                gid = related_todo.get("goal_id")
                if gid:
                    grow = conn.execute(
                        "SELECT * FROM goals WHERE id=?", (gid,)
                    ).fetchone()
                    if grow:
                        related_goal = dict(grow)
        elif goal_id:
            grow = conn.execute(
                "SELECT * FROM goals WHERE id=?", (goal_id,)
            ).fetchone()
            if grow:
                related_goal = dict(grow)
        memory_capture.capture_classify_round(
            round_id=round_id,
            chat_label=chat_label,
            msg_count=len(current_msgs),
            purpose=result.get("purpose", "unclassified"),
            is_high_priority=is_high,
            todo_id=todo_id,
            goal_id=goal_id,
            link_confidence=result.get("link_confidence") or "none",
            reason=(result.get("link_reason") or result.get("reason") or ""),
            related_todo=related_todo,
            related_goal=related_goal,
            messages=current_msgs,
        )
    except Exception as e:
        logger.debug("memory capture classify skipped: %s", e)
    return result


def _close_round(conn, round_id: str) -> None:
    now = datetime.now().isoformat()
    conn.execute(
        """
        UPDATE conversation_rounds
        SET status='closed', ended_at=?, updated_at=?
        WHERE id=?
        """,
        (now, now, round_id),
    )


def _start_round(
    conn,
    *,
    channel: str,
    chat_id: str,
    chat_name: str,
    initiator_id: str,
    initiator_name: str,
    started_at: str,
    prev_round_id: Optional[str] = None,
) -> str:
    rid = _new_round_id()
    conn.execute(
        """
        INSERT INTO conversation_rounds(
            id, channel, chat_id, chat_name, initiator_sender_id, initiator_name,
            status, started_at, prev_round_id, message_count
        ) VALUES (?,?,?,?,?,?, 'open', ?, ?, 0)
        """,
        (
            rid,
            channel,
            chat_id,
            chat_name,
            initiator_id,
            initiator_name,
            started_at,
            prev_round_id,
        ),
    )
    return rid


def _attach_comm_to_round(conn, comm_id: str, round_id: str) -> None:
    conn.execute(
        "UPDATE communications SET conversation_round_id=?, updated_at=datetime('now') WHERE id=?",
        (round_id, comm_id),
    )
    conn.execute(
        """
        UPDATE conversation_rounds
        SET message_count = (
            SELECT COUNT(*) FROM communications WHERE conversation_round_id=?
        ), updated_at=datetime('now')
        WHERE id=?
        """,
        (round_id, round_id),
    )


def on_communication_inserted(conn, comm_id: str) -> None:
    """
    Assign message to conversation round; classify+link when a round closes.
    """
    ensure_conversation_rounds_schema(conn)
    row = conn.execute("SELECT * FROM communications WHERE id=?", (comm_id,)).fetchone()
    if not row:
        return
    comm = dict(row)
    chat_id = (comm.get("chat_id") or "").strip()
    if not chat_id:
        return

    sender_id = (comm.get("sender_id") or comm.get("sender_name") or "").strip()
    sender_name = (comm.get("sender_name") or sender_id or "").strip()
    received_at = comm.get("received_at") or datetime.now().isoformat()
    channel = comm.get("channel") or "feishu"
    chat_name = comm.get("chat_name") or ""

    open_round = _get_open_round(conn, chat_id)
    closed_round_id: Optional[str] = None

    if not open_round:
        prev = _prev_closed_round(conn, chat_id, received_at)
        rid = _start_round(
            conn,
            channel=channel,
            chat_id=chat_id,
            chat_name=chat_name,
            initiator_id=sender_id,
            initiator_name=sender_name,
            started_at=received_at,
            prev_round_id=prev["id"] if prev else None,
        )
        _attach_comm_to_round(conn, comm_id, rid)
        return

    initiator = (open_round.get("initiator_sender_id") or "").strip()
    has_other = bool(open_round.get("has_other_reply"))

    if sender_id == initiator:
        if has_other:
            closed_round_id = open_round["id"]
            _close_round(conn, closed_round_id)
            prev = open_round
            rid = _start_round(
                conn,
                channel=channel,
                chat_id=chat_id,
                chat_name=chat_name,
                initiator_id=sender_id,
                initiator_name=sender_name,
                started_at=received_at,
                prev_round_id=closed_round_id,
            )
            _attach_comm_to_round(conn, comm_id, rid)
        else:
            _attach_comm_to_round(conn, comm_id, open_round["id"])
    else:
        conn.execute(
            "UPDATE conversation_rounds SET has_other_reply=1, updated_at=datetime('now') WHERE id=?",
            (open_round["id"],),
        )
        _attach_comm_to_round(conn, comm_id, open_round["id"])

    if closed_round_id:
        try:
            classification = classify_and_link_round(conn, closed_round_id)
            if classification:
                import communication_auto_reply

                communication_auto_reply.try_auto_reply_for_round(
                    conn, closed_round_id, classification
                )
        except Exception as e:
            logger.warning("round classify/link failed for %s: %s", closed_round_id, e)

    try:
        import communication_auto_reply

        communication_auto_reply.on_communication_created(conn, comm_id)
    except Exception:
        pass
