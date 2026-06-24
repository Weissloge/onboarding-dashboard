"""OpenAI-compatible POST /v1/embeddings for local BGE (Memory Gateway hybrid recall)."""
from __future__ import annotations

import asyncio
import os
from typing import Any

from fastapi import FastAPI, HTTPException, Request

import embedding_client

EMBEDDING_SERVICE_API_KEY = (
    os.environ.get("EMBEDDING_SERVICE_API_KEY")
    or os.environ.get("MEMORY_EMBEDDING_API_KEY")
    or ""
).strip()


def _verify_service_token(request: Request) -> None:
    if not EMBEDDING_SERVICE_API_KEY:
        client = (request.client.host if request.client else "") or ""
        if client not in ("127.0.0.1", "::1"):
            raise HTTPException(
                503,
                "EMBEDDING_SERVICE_API_KEY not configured (localhost-only without key)",
            )
        return
    auth = (request.headers.get("Authorization") or "").strip()
    if not auth.lower().startswith("bearer "):
        raise HTTPException(401, "Missing Bearer token")
    token = auth[7:].strip()
    if token != EMBEDDING_SERVICE_API_KEY:
        raise HTTPException(403, "Invalid embedding service token")


def _normalize_inputs(raw: Any) -> list[str]:
    if raw is None:
        raise HTTPException(400, "input is required")
    if isinstance(raw, str):
        return [raw]
    if isinstance(raw, list):
        if not raw:
            return []
        if not all(isinstance(x, str) for x in raw):
            raise HTTPException(400, "input array must contain strings")
        return raw
    raise HTTPException(400, "input must be a string or array of strings")


def create_embeddings_response(body: dict[str, Any]) -> dict[str, Any]:
    if not embedding_client.embedding_configured_runtime():
        raise HTTPException(503, "Embedding backend not configured")

    texts = _normalize_inputs(body.get("input"))
    model_req = (body.get("model") or "").strip()

    if not texts:
        return {
            "object": "list",
            "data": [],
            "model": model_req or embedding_client.LOCAL_EMBEDDING_MODEL,
            "usage": {"prompt_tokens": 0, "total_tokens": 0},
        }

    batch = embedding_client.embed_batch(texts)
    model_name = model_req or (batch[0][1] if batch else embedding_client.LOCAL_EMBEDDING_MODEL)
    data = [
        {"object": "embedding", "index": i, "embedding": vec}
        for i, (vec, _) in enumerate(batch)
    ]
    return {
        "object": "list",
        "data": data,
        "model": model_name,
        "usage": {"prompt_tokens": 0, "total_tokens": 0},
    }


def register_embedding_routes(app: FastAPI) -> None:
    @app.post("/v1/embeddings")
    async def openai_embeddings(request: Request) -> dict[str, Any]:
        _verify_service_token(request)
        body = await request.json()
        if not isinstance(body, dict):
            raise HTTPException(400, "JSON body must be an object")
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, create_embeddings_response, body)
