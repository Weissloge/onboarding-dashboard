#!/usr/bin/env python3
"""Compare legacy Python detect vs v2.1 intel pipeline (dry-run, no DB writes)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _load_env_file() -> None:
    env_path = os.path.join(ROOT, ".env")
    if not os.path.isfile(env_path):
        return
    with open(env_path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, _, v = line.partition("=")
            k, v = k.strip(), v.strip().strip('"').strip("'")
            if k and k not in os.environ:
                os.environ[k] = v


def legacy_detect_only() -> dict:
    _load_env_file()
    sys.path.insert(0, ROOT)
    import sqlite3

    import intel_client

    db = os.environ.get("DB_PATH", os.path.join(ROOT, "data.db"))
    conn = sqlite3.connect(db, timeout=30.0)
    conn.execute("PRAGMA busy_timeout=30000")
    t0 = time.time()
    detected = intel_client.detect_source_updates(conn)
    conn.close()
    return {
        "profile": "legacy_python_detect_only",
        "detect_mode": "python",
        "source_updates": len(detected.get("source_updates") or []),
        "bili_updates": detected.get("bili_updates", 0),
        "feed_updates": detected.get("feed_updates", 0),
        "feed_sources_hit": detected.get("feed_sources_hit", 0),
        "elapsed_sec": round(time.time() - t0, 1),
        "ok": True,
    }


def v2_legacy_dry_sync(timeout_sec: int = 900) -> dict:
    return _run_dry_sync(
        profile="v2_legacy_dry_run",
        python_detect=True,
        timeout_sec=timeout_sec,
        legacy=True,
    )


def _run_dry_sync(
    *,
    profile: str,
    python_detect: bool,
    timeout_sec: int,
    legacy: bool = False,
) -> dict:
    env = os.environ.copy()
    env["INTEL_PYTHON_DETECT"] = "1" if python_detect else "0"
    if legacy:
        env["INTEL_SYNC_LEGACY"] = "1"
    else:
        env.pop("INTEL_SYNC_LEGACY", None)
    env["INTEL_SYNC_DRY_RUN"] = "1"
    env["INTEL_AGENT_SEARCH"] = "0"
    env["INTEL_RESUMMARIZE_ON_SYNC"] = "0"
    env["INTEL_HERMES_TIMEOUT"] = str(timeout_sec)
    env.setdefault("DB_PATH", os.path.join(ROOT, "data.db"))
    env["OB_ROOT"] = ROOT
    code = (
        "import json, os, sqlite3, sys; "
        "sys.path.insert(0, os.environ['OB_ROOT']); "
        "import intel_client; "
        "c=sqlite3.connect(os.environ['DB_PATH'], timeout=30); "
        "c.execute('PRAGMA busy_timeout=30000'); "
        "print(json.dumps(intel_client.sync_intel_sources(c), ensure_ascii=False)); "
        "c.close()"
    )
    t0 = time.time()
    proc = subprocess.run(
        [sys.executable, "-c", code],
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout_sec + 300,
    )
    elapsed = round(time.time() - t0, 1)
    if proc.returncode != 0:
        return {
            "profile": profile,
            "ok": False,
            "elapsed_sec": elapsed,
            "error": (proc.stderr or proc.stdout or "")[-800:],
        }
    line = proc.stdout.strip().splitlines()[-1]
    stats = json.loads(line)
    stats["profile"] = profile
    stats["elapsed_sec"] = elapsed
    return stats


def main() -> int:
    _load_env_file()
    results: list[dict] = []

    legacy = legacy_detect_only()
    results.append(legacy)
    print("=== legacy_python_detect_only ===")
    print(json.dumps(legacy, ensure_ascii=False, indent=2))

    curate_timeout = int(os.environ.get("INTEL_COMPARE_CURATE_TIMEOUT", "900"))
    print(f"\n=== v3_skill_api_dry_run (timeout={curate_timeout}s) ===", flush=True)
    v3 = _run_dry_sync(
        profile="v3_skill_api_dry_run",
        python_detect=False,
        timeout_sec=curate_timeout,
    )
    print(json.dumps(v3, ensure_ascii=False, indent=2))
    results.append(v3)

    scan_timeout = int(os.environ.get("INTEL_COMPARE_TIMEOUT", "1200"))
    if os.environ.get("INTEL_COMPARE_SKIP_SKILL_SCAN", "").strip().lower() not in (
        "1",
        "true",
        "yes",
    ):
        print(
            f"\n=== v2_skill_scan_dry_run (skill 扫源, timeout={scan_timeout}s) ===",
            flush=True,
        )
        v2_scan = _run_dry_sync(
            profile="v2_legacy_dry_run",
            python_detect=True,
            timeout_sec=scan_timeout,
            legacy=True,
        )
        print(json.dumps(v2_scan, ensure_ascii=False, indent=2))
        results.append(v2_scan)

    print("\n=== summary ===")
    for s in results:
        updates = s.get("source_updates", s.get("raw_candidates", s.get("selected", "-")))
        print(
            f"{s.get('profile')}: ok={s.get('ok')} "
            f"updates={updates} selected={s.get('selected', '-')} "
            f"rejected={s.get('rejected', '-')} "
            f"elapsed={s.get('elapsed_sec')}s "
            f"notes={(s.get('notes') or '')[:70]}"
        )

    # Pass if legacy detect works and v2 curate path works (production cron uses skill scan separately)
    required = [legacy, v3]
    return 0 if all(r.get("ok") for r in required) else 1


if __name__ == "__main__":
    raise SystemExit(main())
