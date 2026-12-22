"""Full-search job protocol; one final result, no partial publication."""
import json, time, re
from fastapi import HTTPException
P="marketlab:kaggle:full:v1:"
TTL=7200

def key(job):
    if not isinstance(job,str) or not re.fullmatch(r"[a-f0-9-]{36}",job):
        raise HTTPException(400,"Invalid search ID")
    return P+job

def submit(db, data):
    k=key(data.get("id"))
    q,filters=data.get("q",""),data.get("filters","")
    if not isinstance(q,str) or not isinstance(filters,str) or len(q)>100 or len(filters)>50000:
        raise HTTPException(400,"Invalid search")
    if not db.exists(P+"ready"):raise HTTPException(503,"Kaggle worker offline")
    if db.exists(k+":cancel"):return {"state":"cancelled"}
    if db.set(k+":input",json.dumps({"q":q,"filters":filters}),nx=True,ex=TTL):
        db.rpush(P+"queue",data["id"])
    return {"state":"queued"}

def cancel(db,job):
    k=key(job)
    db.set(k+":cancel","1",ex=TTL)
    db.delete(k+":result",k+":input")
    return {"state":"cancelled"}

def status(db,job):
    k=key(job)
    if db.exists(k+":cancel"):return {"state":"cancelled"}
    raw=db.get(k+":result")
    if raw:return json.loads(raw)
    if not db.exists(k+":input"):return {"state":"expired"}
    if not db.exists(P+"ready"):return {"state":"offline"}
    return {"state":"pending"}

def scan(q,filters,stopped,page_fn,sort_fn,config):
    found={};cursor="";seen=set();scanned=0
    while True:
        if stopped():return None
        started=time.monotonic()
        page=page_fn(q,filters,cursor,1,True)
        if stopped():return None
        if page.get("page_error"):raise RuntimeError("Search page failed")
        for item in page["items"]:
            ident=item.get("group_key") or item["event_id"]
            old=found.get(ident)
            if old and isinstance(old.get("matched_position_ids"),list) and isinstance(item.get("matched_position_ids"),list):
                rep=old if config.get("api_order") else sort_fn([old,item],config)[0]
                ids=list(dict.fromkeys(old["matched_position_ids"]+item["matched_position_ids"]))
                contracts={}
                for c in old.get("contracts",[])+item.get("contracts",[]):
                    mid=c["market_id"]
                    positions={p["id"]:p for p in contracts.get(mid,{}).get("positions",[])+c.get("positions",[])}
                    contracts[mid]={**c,"positions":list(positions.values())}
                item={**rep,"matched_position_ids":ids,"match_count":len(ids),"contracts":list(contracts.values())}
            found[ident]=item
        scanned+=page.get("scanned",0)
        cursor=page.get("next_cursor")
        if not cursor:break
        if cursor in seen:raise RuntimeError("Repeated cursor")
        seen.add(cursor)
        until=started+max(.65,page.get("delay_ms",650)/1000)
        while time.monotonic()<until:
            if stopped():return None
            time.sleep(min(.2,max(0,until-time.monotonic())))
    return {"state":"done","items":list(found.values()) if config.get("api_order") else sort_fn(found.values(),config),"scanned":scanned}

def serve(db,runtime=11*3600):
    import threading
    from app import _discover_poly_page,discovery_config,discovery_sort
    if db is None:raise RuntimeError("Redis configuration missing")
    db.ping()
    print("Redis connected",flush=True)
    lock=db.lock(P+"lock",timeout=120,thread_local=False)
    if not lock.acquire(blocking=False):raise RuntimeError("Worker already active")
    stop=threading.Event()
    def renew():
        while not stop.is_set():
            try:
                lock.extend(120,replace_ttl=True)
                db.set(P+"ready","1",ex=90)
            except Exception as exc:
                print("Heartbeat failed:",type(exc).__name__,flush=True)
                stop.set();return
            stop.wait(40)
    thread=threading.Thread(target=renew,daemon=True);thread.start()
    deadline=time.monotonic()+runtime
    try:
        # Recover jobs left by the previous worker.
        while db.lmove(P+"processing",P+"queue","RIGHT","LEFT"):
            if stop.is_set():return
        while not stop.is_set() and time.monotonic()<deadline:
            entry=db.lmove(P+"queue",P+"processing","LEFT","RIGHT")
            if not entry:
                stop.wait(15)
                continue
            k=key(entry);raw=db.get(k+":input")
            if not raw or db.exists(k+":cancel") or db.exists(k+":result"):
                db.lrem(P+"processing",1,entry)
                continue
            last_check=0.0
            cancelled=False
            def stopped():
                nonlocal last_check,cancelled
                now=time.monotonic()
                if stop.is_set() or now>=deadline or cancelled:return True
                if now-last_check>=2:
                    cancelled=bool(db.exists(k+":cancel"))
                    last_check=now
                return cancelled
            try:
                data=json.loads(raw)
                result=scan(**data,stopped=stopped,page_fn=_discover_poly_page,sort_fn=discovery_sort,config=discovery_config(data["filters"],"polymarket"))
                if result is None:continue
                encoded=json.dumps(result,allow_nan=False)
                if len(encoded.encode())>8*1024*1024:raise RuntimeError("Result exceeds pilot storage limit")
            except Exception:
                encoded=json.dumps({"state":"error","detail":"Kaggle search failed; no partial results published"})
            if not stopped() and not db.exists(k+":cancel"):
                db.set(k+":result",encoded,ex=TTL)
                if db.exists(k+":cancel"):db.delete(k+":result")
                db.lrem(P+"processing",1,entry)
    finally:
        stop.set();thread.join(timeout=5)
        if lock.owned():db.delete(P+"ready");lock.release()

if __name__=="__main__":
    from app import shared_store
    serve(shared_store())
