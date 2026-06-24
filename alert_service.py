"""Generic ops alerts — exponential backoff + Feishu IM to operator.

Backoff steps (seconds): 1m → 2m → 4m → 8m → 15m (cap).
Alert: after the 3rd consecutive failure (i.e. 4-minute backoff step exhausted).
"""
from __future__ import annotations

import logging
import os
import threading
import time
from dataclasses import dataclass, field
from typing import Callable, Optional, TypeVar

logger = logging.getLogger("onboarding.alert")

BACKOFF_SECONDS = (60, 120, 240, 480, 900)
# 0-indexed failure count when to fire Feishu alert (3rd failure = after 1m+2m retries)
ALERT_AFTER_FAILURES = 3

T = TypeVar("T")

_lock = threading.Lock()
_alerted: dict[str, float] = {}
ALERT_COOLDOWN_SEC = int(os.environ.get("ALERT_COOLDOWN_SEC", str(6 * 3600)))


def _alerts_enabled() -> bool:
    return os.environ.get("ONBOARDING_FEISHU_ALERTS", "1").strip().lower() not in (
        "0",
        "false",
        "no",
        "off",
    )


def send_alert(
    *,
    app: str,
    title: str,
    body: str,
    incident_key: str = "",
    force: bool = False,
) -> bool:
    """Send Feishu text alert. Debounced per incident_key."""
    if not force and not _alerts_enabled():
        return False
    key = incident_key or f"{app}:{title}"
    now = time.time()
    with _lock:
        last = _alerted.get(key, 0.0)
        if not force and now - last < ALERT_COOLDOWN_SEC:
            logger.debug("alert suppressed (cooldown): %s", key)
            return False
        _alerted[key] = now

    try:
        import feishu_notify

        full_title = f"{app} · {title}" if app else title
        return feishu_notify.send_operator_text(full_title, body, force=True)
    except Exception as e:
        logger.warning("send_alert failed: %s", e)
        return False


def backoff_sleep_seconds(failure_index: int) -> int:
    idx = min(max(failure_index, 0), len(BACKOFF_SECONDS) - 1)
    return BACKOFF_SECONDS[idx]


@dataclass
class RetryState:
    app: str
    component: str
    failures: int = 0
    last_error: str = ""
    _alerted: bool = field(default=False, repr=False)

    @property
    def incident_key(self) -> str:
        return f"{self.app}:{self.component}"

    def record_success(self) -> None:
        if self.failures:
            logger.info("%s recovered after %d failure(s)", self.incident_key, self.failures)
        self.failures = 0
        self.last_error = ""
        self._alerted = False

    def record_failure(self, error: Exception | str) -> int:
        self.failures += 1
        self.last_error = str(error).strip()[:500]
        sleep_sec = backoff_sleep_seconds(self.failures - 1)
        logger.warning(
            "%s failure #%d: %s — retry in %ds",
            self.incident_key,
            self.failures,
            self.last_error,
            sleep_sec,
        )
        if self.failures >= ALERT_AFTER_FAILURES and not self._alerted:
            self._alerted = True
            send_alert(
                app=self.app,
                title=f"{self.component} 连续失败",
                body=(
                    f"已连续失败 {self.failures} 次。\n"
                    f"下次重试间隔：{sleep_sec}s\n"
                    f"最近错误：{self.last_error}"
                ),
                incident_key=self.incident_key,
            )
        return sleep_sec


def run_with_retry(
    fn: Callable[[], T],
    *,
    app: str,
    component: str,
    state: Optional[RetryState] = None,
    max_attempts: int = 0,
) -> T:
    """Run fn once; on failure sleep with backoff and retry until success."""
    st = state or RetryState(app=app, component=component)
    attempt = 0
    while True:
        attempt += 1
        try:
            result = fn()
            st.record_success()
            return result
        except Exception as e:
            if max_attempts and attempt >= max_attempts:
                raise
            time.sleep(st.record_failure(e))
