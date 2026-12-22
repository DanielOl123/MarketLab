"""Opt-in Redis RPC for Polymarket discovery pages. No automation scheduling."""
import json
import time
import uuid
from fastapi import HTTPException

PREFIX = "marketlab:kaggle:search:v1:"
QUEUE = PREFIX + "queue"
HEARTBEAT = PREFIX + "heartbeat"

def request_page(db, q, filters, cursor, batch, include_categories):
    if not db.exists(HEARTBEAT):
        raise HTTPException(503, "Kaggle search worker unavailable")
    if len(q)>100 or len(cursor)>8000 or batch!=1 or len(filters)>50000:
        raise HTTPException(400, "Invalid discovery request")
    job = uuid.uuid4().hex
    key = PREFIX + job
    payload = json.dumps(dict(q=q, filters=filters, cursor=cursor, batch=batch,
                              include_categories=include_categories))
    with db.pipeline() as p:
        p.set(key+":input", payload, ex=90)
        p.rpush(QUEUE, job)
        p.expire(QUEUE, 120)
        p.execute()
    deadline = time.monotonic()+55
    try:
        while time.monotonic()<deadline:
            raw = db.get(key+":result")
            if raw:
                result = json.loads(raw)
                if "error" in result:
                    raise HTTPException(result["status"], result["error"])
                return result["page"]
            time.sleep(0.5)
        raise HTTPException(504, "Kaggle search page timed out")
    finally:
        db.delete(key+":input", key+":result")

def serve(db, page_fn, runtime_seconds=11*3600):
    """One worker per Redis namespace; expired jobs are skipped."""
    import threading
    from redis.exceptions import LockError
    lock = db.lock(PREFIX+"worker-lock", timeout=60, thread_local=False)
    if not lock.acquire(blocking=False):
        raise RuntimeError("Search worker already running")
    stop = threading.Event()
    def renew():
        while not stop.is_set():
            try:
                lock.extend(60, replace_ttl=True)
                db.set(HEARTBEAT, "ready", ex=25)
            except Exception:
                stop.set()
                return
            stop.wait(10)
    thread = threading.Thread(target=renew, daemon=True)
    thread.start()
    deadline = time.monotonic()+runtime_seconds
    try:
        while not stop.is_set() and time.monotonic()<deadline:
            item = db.blpop(QUEUE, timeout=1)
            if not item:
                continue
            job = item[1]
            key = PREFIX+job
            raw = db.get(key+":input")
            if not raw:
                continue
            try:
                page = page_fn(**json.loads(raw))
                result = {"page":page}
            except HTTPException as exc:
                result = {"error":str(exc.detail), "status":exc.status_code}
            except Exception:
                result = {"error":"Kaggle discovery failed", "status":502}
            if not stop.is_set() and db.exists(key+":input"):
                db.set(key+":result", json.dumps(result, allow_nan=False), ex=90)
    finally:
        stop.set()
        thread.join(timeout=5)
        try:
            if lock.owned():
                db.delete(HEARTBEAT)
                lock.release()
        except LockError:
            pass

if __name__ == "__main__":
    from app import shared_store, _discover_poly_page
    serve(shared_store(), _discover_poly_page)
