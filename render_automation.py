"""Render-only automation control, verified via the configured Telegram chat."""
import hashlib
import json
import os
import re
import secrets
import time

import requests
from fastapi import APIRouter, BackgroundTasks, HTTPException, Request, Response
from app import shared_store, discovery_config
from automation_preferences import DEFAULTS, KEY, preferences, validate
from automation_auth import verify_qstash
from automation_scheduler import reset_timer, run_cycle

router = APIRouter(prefix="/api/render-automation")
P = "marketlab:automation:"
AUTH = P + "owner:"
COOKIE = "ml_automation_owner"
PATH = "/api/render-automation"
SESSION_TTL = 30 * 86400


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def configured():
    return bool((os.getenv("MARKETLAB_TELEGRAM_BOT_TOKEN") or os.getenv("TELEGRAM_BOT_TOK"))
        and (os.getenv("MARKETLAB_TELEGRAM_CHAT_ID") or os.getenv("TELEGRAM_CHAT_ID"))
        and os.getenv("QSTASH_TOKEN") and os.getenv("QSTASH_CURRENT_SIGNING_KEY")
        and os.getenv("MARKETLAB_AUTOMATION_URL"))


def owner(request, db):
    token = request.cookies.get(COOKIE, "")
    return bool(re.fullmatch(r"[a-f0-9]{64}", token) and db.exists(AUTH + "session:" + digest(token)))


def require_owner(request, db):
    if not owner(request, db):
        raise HTTPException(401, "Telegram verification required")


def state(db):
    prefs = preferences(db)
    return {"paired": True, "enabled": db.get(P + "enabled") == "1",
            "interval_minutes": prefs["interval_minutes"], "remaining_percent": prefs["remaining_percent"],
            "configured": configured()}


@router.get("/status")
def status(request: Request):
    db = shared_store()
    if not owner(request, db):
        return {"paired": False, "enabled": False, "interval_minutes": DEFAULTS["interval_minutes"],
                "remaining_percent": DEFAULTS["remaining_percent"], "configured": configured()}
    return state(db)


@router.post("/pair")
def pair():
    if not configured():
        raise HTTPException(503, "Telegram or scheduler not configured")
    db = shared_store()
    if not db.set(AUTH + "pair-rate", "1", nx=True, ex=300):
        raise HTTPException(429, "Verification already requested. Wait five minutes before requesting a new code.")
    challenge = secrets.token_hex(16)
    code = secrets.token_hex(4).upper()
    db.set(AUTH + "challenge:" + challenge, digest(challenge + code), ex=300)
    token = os.getenv("MARKETLAB_TELEGRAM_BOT_TOKEN") or os.getenv("TELEGRAM_BOT_TOK")
    chat = os.getenv("MARKETLAB_TELEGRAM_CHAT_ID") or os.getenv("TELEGRAM_CHAT_ID")
    try:
        r = requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat, "text": "Market Lab verification code: " + code + "\nValid for 5 minutes. Do not share it."},
            timeout=(5, 10))
        if not r.ok or r.json().get("ok") is not True:
            raise ValueError()
    except Exception:
        db.delete(AUTH + "challenge:" + challenge)
        raise HTTPException(503, "Telegram verification delivery failed") from None
    return {"challenge": challenge}


@router.post("/verify")
def verify(data: dict, response: Response):
    challenge, code = data.get("challenge", ""), data.get("code", "")
    if not isinstance(challenge, str) or not re.fullmatch(r"[a-f0-9]{32}", challenge) or not isinstance(code, str):
        raise HTTPException(400, "Invalid verification")
    code = code.strip().upper()
    if not re.fullmatch(r"[A-F0-9]{8}", code):
        raise HTTPException(400, "Enter the 8-character Telegram code")
    db = shared_store()
    key = AUTH + "challenge:" + challenge
    if not db.exists(key):
        raise HTTPException(401, "Incorrect or expired verification code")
    attempts = key + ":attempts"
    db.set(attempts, 0, ex=300, nx=True)
    count = db.incr(attempts)
    if count > 5:
        db.delete(key)
        raise HTTPException(429, "Too many attempts; request a new code")
    expected = db.get(key)
    if not expected or not secrets.compare_digest(expected, digest(challenge + code)):
        raise HTTPException(401, "Incorrect or expired verification code")
    # Consume atomically so concurrent requests cannot redeem the code twice.
    if db.getdel(key) != expected:
        raise HTTPException(401, "Verification expired")
    token = secrets.token_hex(32)
    db.set(AUTH + "session:" + digest(token), "1", ex=SESSION_TTL)
    response.set_cookie(COOKIE, token, max_age=SESSION_TTL, httponly=True, secure=True, samesite="strict", path=PATH)
    return state(db)


def schedule(db, interval):
    try:
        reset_timer(db, interval, target_path=PATH + "/scan")
    except Exception:
        raise HTTPException(503, "Automation scheduling failed") from None


@router.post("/settings")
def settings(request: Request, data: dict):
    db = shared_store()
    require_owner(request, db)
    enabled = data.get("enabled")
    if type(enabled) is not bool:
        raise HTTPException(400, "Invalid Automation switch")
    try:
        prefs = validate(data)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    snapshot = None
    if enabled:
        if not configured():
            raise HTTPException(503, "Telegram or scheduler not configured")
        payload, query = data.get("payload"), data.get("q", "")
        if not isinstance(payload, str) or not isinstance(query, str) or len(query) > 100:
            raise HTTPException(400, "Invalid Polymarket search settings")
        discovery_config(payload, "polymarket")
        snapshot = json.dumps({"payload": payload, "q": query})
    with db.lock(P + "settings-lock", timeout=60, blocking_timeout=10):
        old = preferences(db)
        was_enabled = db.get(P + "enabled") == "1"
        if not enabled:
            db.mset({P + "enabled": "0", KEY: json.dumps(prefs)})
            db.delete(P + "started")
            schedule(db, None)
        else:
            changed = not was_enabled or db.get(P + "owner-config") != snapshot or old != prefs
            db.mset({P + "enabled": "1", KEY: json.dumps(prefs), P + "owner-config": snapshot})
            if changed:
                db.set(P + "started", secrets.token_hex(16))
            if not was_enabled or old["interval_minutes"] != prefs["interval_minutes"] or not db.get(P + "timer-token"):
                try:
                    schedule(db, 0.1 if not was_enabled else prefs["interval_minutes"])
                except HTTPException:
                    db.set(P + "enabled", "0")
                    db.delete(P + "started")
                    raise
    return state(db)


def execute_cycle():
    db = shared_store()
    lock = db.lock(P + "scan-lock", timeout=900, blocking_timeout=0)
    if not lock.acquire():
        return
    try:
        if db.get(P + "enabled") != "1" or not db.get(P + "owner-config"):
            return
        db.set(P + "stage", "scanning")
        result = run_cycle(db, schedule=False)
        db.hset(P + "progress", mapping={"finished": time.time(), "sent": result.get("sent", 0)})
        db.set(P + "stage", "waiting")
    except Exception as exc:
        db.hset(P + "progress", mapping={"error": type(exc).__name__, "finished": time.time()})
        db.set(P + "stage", "error")
    finally:
        if lock.owned():
            lock.release()


@router.post("/scan")
async def scan_callback(request: Request, data: dict, background_tasks: BackgroundTasks):
    verify_qstash(request, await request.body())
    from starlette.concurrency import run_in_threadpool
    def claim():
        db = shared_store()
        with db.lock(P + "settings-lock", timeout=60, blocking_timeout=10):
            if db.get(P + "enabled") != "1" or not db.get(P + "owner-config"):
                return False
            if not data.get("timer") or data["timer"] != db.get(P + "timer-token"):
                return False
            schedule(db, preferences(db)["interval_minutes"])
            if db.exists(P + "scan-lock") or db.get(P + "manual-owner"):
                return False
            return True
    if await run_in_threadpool(claim):
        background_tasks.add_task(execute_cycle)
        return {"queued": True}
    return {"skipped": True}


@router.post("/activity")
def activity(request: Request, data: dict):
    db = shared_store()
    require_owner(request, db)
    job = data.get("job", "")
    if not isinstance(job, str) or not re.fullmatch(r"[a-f0-9-]{36}", job):
        raise HTTPException(400, "Invalid manual search")
    if db.get(P + "enabled") != "1":
        return {"enabled": False}
    if data.get("active") is True:
        db.set(P + "manual-generation", job)
        db.set(P + "manual-owner", job, ex=90)
    else:
        db.eval("if redis.call('GET',KEYS[1])==ARGV[1] then return redis.call('DEL',KEYS[1]) end return 0",
                1, P + "manual-owner", job)
    return {"ok": True}
