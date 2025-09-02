from __future__ import annotations
import time, uuid
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from ratelimit.token_bucket import BucketStore
from metering.sqlite_store import UsageStore
from fastapi.middleware.cors import CORSMiddleware
from fastapi import status


app = FastAPI(title="usage-meter", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],       # tighten later
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/health", status_code=status.HTTP_200_OK)
def health():
    return {"ok": True}

# simple in-proc limiter, tune for demo
rl = BucketStore(capacity=100.0, refill_per_sec=50.0)
us = UsageStore("usage.db")

class RequestIn(BaseModel):
    user_id: str = Field(min_length=1)
    tokens: int = Field(ge=0)
    model: str | None = None
    request_id: str | None = None

@app.post("/v1/requests")
def handle_request(body: RequestIn):
    # idempotency: client may supply request_id; otherwise generate
    rid = body.request_id or str(uuid.uuid4())
    if not rl.allow(body.user_id, cost=body.tokens):
        raise HTTPException(status_code=429, detail="rate_limited")
    ts = int(time.time())
    ok = us.add_event(body.user_id, ts, int(body.tokens), rid, model=body.model or "unknown")
    # If duplicate, we return 200 with info; real systems may 409
    return {"ok": True, "idempotent": not ok, "request_id": rid}

@app.get("/v1/usage/total")
def total(user_id: str):
    return {"user_id": user_id, "total": us.total(user_id)}

@app.get("/v1/usage/range_total")
def range_total(user_id: str, start: int, end: int):
    return {"user_id": user_id, "start": start, "end": end, "total": us.range_total(user_id, start, end)}

@app.get("/v1/usage/top_k")
def top_k(k: int, start: int, end: int):
    return {"top": us.top_k(k, start, end)}