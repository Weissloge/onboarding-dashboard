"""Text embeddings — local sentence-transformers (default) or OpenAI-compatible API."""
from __future__ import annotations

import json
import logging
import os
import struct
import threading
import time
from typing import Optional
from urllib.request import Request, urlopen

logger = logging.getLogger("onboarding.embedding")

EMBEDDING_WARMUP = os.environ.get("EMBEDDING_WARMUP", "1").strip().lower() not in (
    "0",
    "false",
    "no",
)

_warmup_done = threading.Event()
_warmup_started = False
_warmup_lock = threading.Lock()

EMBEDDING_MODE = os.environ.get("EMBEDDING_MODE", "local").strip().lower()
LOCAL_EMBEDDING_MODEL = os.environ.get(
    "LOCAL_EMBEDDING_MODEL", "BAAI/bge-small-zh-v1.5"
).strip()
EMBEDDING_API_URL = os.environ.get(
    "EMBEDDING_API_URL", "https://api.openai.com/v1"
).rstrip("/")
EMBEDDING_API_KEY = os.environ.get("EMBEDDING_API_KEY", "").strip()
EMBEDDING_MODEL = os.environ.get("EMBEDDING_MODEL", "text-embedding-3-small").strip()

_local_model = None
_local_lock = threading.Lock()
_local_available: Optional[bool] = None


def _try_load_local_model():
    global _local_model, _local_available
    with _local_lock:
        if _local_available is False:
            return None
        if _local_model is not None:
            return _local_model
        try:
            from sentence_transformers import SentenceTransformer

            logger.info("loading local embedding model: %s", LOCAL_EMBEDDING_MODEL)
            local_files_only = os.environ.get("HF_HUB_OFFLINE", "").strip().lower() in (
                "1",
                "true",
                "yes",
            )
            _local_model = SentenceTransformer(
                LOCAL_EMBEDDING_MODEL,
                local_files_only=local_files_only,
            )
            _local_available = True
            return _local_model
        except Exception as e:
            logger.warning("local embedding model unavailable: %s", e)
            _local_available = False
            return None


def embedding_mode_fast() -> str:
    """Configured mode label without loading the local model (safe for /stats)."""
    if EMBEDDING_MODE == "api" and EMBEDDING_API_KEY:
        return "api"
    if EMBEDDING_MODE == "local":
        return "local"
    if EMBEDDING_API_KEY:
        return "api"
    return "keyword"


def embedding_mode() -> str:
    if EMBEDDING_MODE == "api" and EMBEDDING_API_KEY:
        return "api"
    if _try_load_local_model() is not None:
        return "local"
    if EMBEDDING_API_KEY:
        return "api"
    return "keyword"


def embedding_configured() -> bool:
    return embedding_mode_fast() in ("local", "api")


def embedding_configured_runtime() -> bool:
    return embedding_mode() in ("local", "api")


def _embed_local(text: str) -> tuple[list[float], str]:
    model = _try_load_local_model()
    if model is None:
        raise RuntimeError("local embedding model not available")
    payload = text.strip()[:8000] or " "
    vec = model.encode(payload, normalize_embeddings=True)
    return [float(x) for x in vec], LOCAL_EMBEDDING_MODEL


def _embed_api(text: str) -> tuple[list[float], str]:
    if not EMBEDDING_API_KEY:
        raise RuntimeError("EMBEDDING_API_KEY not configured")
    payload = text.strip()[:8000] or " "
    req = Request(
        f"{EMBEDDING_API_URL}/embeddings",
        data=json.dumps({"model": EMBEDDING_MODEL, "input": payload}).encode(),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {EMBEDDING_API_KEY}",
        },
        method="POST",
    )
    with urlopen(req, timeout=60) as resp:
        data = json.loads(resp.read())
    items = data.get("data") or [{}]
    vec = items[0].get("embedding") or []
    if not vec:
        raise RuntimeError(f"empty embedding response: {data}")
    return [float(x) for x in vec], EMBEDDING_MODEL


def warmup() -> None:
    """Load embedding backend once per process (local model or API probe)."""
    if not embedding_configured():
        logger.info("embedding warmup skipped (keyword mode)")
        _warmup_done.set()
        return
    t0 = time.perf_counter()
    try:
        mode = embedding_mode()
        if mode == "local":
            _embed_local("warmup")
        elif mode == "api":
            _embed_api("warmup")
        logger.info(
            "embedding warmup done mode=%s in %.1fs",
            mode,
            time.perf_counter() - t0,
        )
    except Exception as e:
        logger.warning("embedding warmup failed: %s", e)
    finally:
        _warmup_done.set()


def start_warmup_background() -> None:
    """Start embedding warmup in a daemon thread; embed_text waits if still loading."""
    global _warmup_started
    if not EMBEDDING_WARMUP:
        _warmup_done.set()
        return
    with _warmup_lock:
        if _warmup_started:
            return
        _warmup_started = True

    def _run() -> None:
        warmup()

    threading.Thread(target=_run, daemon=True, name="embedding-warmup").start()


def embed_text(text: str) -> tuple[list[float], str]:
    """Return (vector, model_name). Prefers local model when EMBEDDING_MODE=local."""
    if EMBEDDING_WARMUP and not _warmup_done.is_set():
        _warmup_done.wait(timeout=180)
    mode = embedding_mode()
    if mode == "local":
        return _embed_local(text)
    if mode == "api":
        return _embed_api(text)
    raise RuntimeError("embedding not configured (install sentence-transformers or set EMBEDDING_API_KEY)")


def embed_batch(texts: list[str]) -> list[tuple[list[float], str]]:
    """Embed multiple strings; uses local batch encode when available."""
    if EMBEDDING_WARMUP and not _warmup_done.is_set():
        _warmup_done.wait(timeout=180)
    cleaned = [(t.strip()[:8000] or " ") for t in texts]
    mode = embedding_mode()
    if mode == "local":
        model = _try_load_local_model()
        if model is None:
            raise RuntimeError("local embedding model not available")
        vectors = model.encode(cleaned, normalize_embeddings=True)
        return [([float(x) for x in vec], LOCAL_EMBEDDING_MODEL) for vec in vectors]
    if mode == "api":
        return [embed_text(t) for t in cleaned]
    raise RuntimeError("embedding not configured (install sentence-transformers or set EMBEDDING_API_KEY)")


def pack_embedding(vec: list[float]) -> bytes:
    return struct.pack(f"{len(vec)}f", *vec)


def unpack_embedding(blob: Optional[bytes]) -> list[float]:
    if not blob:
        return []
    n = len(blob) // 4
    return list(struct.unpack(f"{n}f", blob))


def cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    import math

    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)
