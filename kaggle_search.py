"""Full-search job protocol with incremental batches and authoritative final result."""
import json, time, re, zlib, base64
MAX_DECODED=64*1024*1024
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
    state=db.eval("""
    if redis.call('EXISTS',KEYS[1])==1 then return 'cancelled' end
    if redis.call('EXISTS',KEYS[2])==1 then return 'queued' end
    if redis.call('EXISTS',KEYS[3])==0 then return 'offline' end
    if redis.call('LLEN',KEYS[4])>=100 then return 'busy' end
    redis.call('SET',KEYS[2],ARGV[1],'EX',ARGV[2])
    redis.call('RPUSH',KEYS[4],ARGV[3])
    return 'queued'
    """,4,k+":cancel",k+":input",P+"ready",P+"queue",json.dumps({"q":q,"filters":filters}),TTL,data["id"])
    if state=="offline":raise HTTPException(503,"Kaggle worker offline")
    if state=="busy":raise HTTPException(429,"Search queue full")
    return {"state":state}

def cancel(db,job):
    k=key(job)
    db.eval("""
    redis.call('SET',KEYS[1],'1','EX',ARGV[1])
    redis.call('DEL',KEYS[2],KEYS[3])
    redis.call('LREM',KEYS[4],0,ARGV[2])
    """,4,k+":cancel",k+":result",k+":input",P+"queue",TTL,job)
    return {"state":"cancelled"}

def status(db,job):
    k=key(job)
    state,raw=db.eval("""
    if redis.call('EXISTS',KEYS[1])==1 then return {'cancelled',''} end
    local result=redis.call('GET',KEYS[2])
    if result then return {'result',result} end
    if redis.call('EXISTS',KEYS[3])==0 then return {'expired',''} end
    if redis.call('EXISTS',KEYS[4])==0 then return {'offline',''} end
    return {'pending',''}
    """,4,k+":cancel",k+":result",k+":input",P+"ready")
    if state=="result":return decode_result(raw)
    response={"state":state}
    if state=="pending":
        progress=db.get(k+":progress")
        if progress:response["progress"]=json.loads(progress)
        batches=db.lrange(k+":batches",0,-1)
        if batches:response["batches"]=[decode_result(b) for b in batches]
    return response

def encode_result(result):
    raw=json.dumps(result,allow_nan=False).encode()
    if len(raw)>MAX_DECODED:raise RuntimeError("Result exceeds decoded size limit")
    packed="z1:"+base64.b64encode(zlib.compress(raw)).decode("ascii")
    if len(packed)>8*1024*1024:raise RuntimeError("Compressed result exceeds storage limit")
    return packed

def decode_result(raw):
    if raw.startswith("z1:"):
        decoder=zlib.decompressobj()
        data=decoder.decompress(base64.b64decode(raw[3:],validate=True),MAX_DECODED+1)
        if len(data)>MAX_DECODED or not decoder.eof or decoder.unused_data:
            raise RuntimeError("Invalid compressed result")
        return json.loads(data)
    return json.loads(raw)

def scan(q,filters,stopped,page_fn,sort_fn,config,progress=None,enrich_fn=None,batch=None):
    found={};cursor="";seen=set();scanned=0
    began=time.monotonic();unit=None;pages=0
    dirty={};published=False;last_batch=began
    def flush(force=False):
        nonlocal published,last_batch
        if not batch or not dirty or stopped():return
        while dirty:
            limit=10 if published else 3
            if len(dirty)<limit and not force and time.monotonic()-last_batch<3:return
            keys=list(dirty)[:limit]
            batch([dirty.pop(k) for k in keys]);published=True;last_batch=time.monotonic()
    def report(stage):
        elapsed=max(0,time.monotonic()-began)
        if progress:progress({"stage":stage,"scanned":scanned,"matches":len(found),"unit":unit,"pages":pages,"elapsed":round(elapsed,1),"rate":round(scanned/max(elapsed,.001),1)})
    from concurrent.futures import ThreadPoolExecutor, TimeoutError
    def consume(page):
        nonlocal scanned,unit,pages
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
            dirty[ident]=item
            flush()
        scanned+=page.get("scanned",0)
        unit=page.get("scan_unit","events");pages+=1
        report("scanning")
    def enrich(page):
        return {**page,"items":enrich_fn(page["items"])}
    def await_page(future):
        while not stopped():
            try:return future.result(timeout=.1)
            except TimeoutError:
                if future.done():raise
        return None
    report("scanning")
    pool=ThreadPoolExecutor(max_workers=1,thread_name_prefix="kaggle-enrich") if enrich_fn else None
    pending=None
    try:
        while True:
            if stopped():return None
            started=time.monotonic()
            page=page_fn(q,filters,cursor,1,not bool(enrich_fn))
            if stopped():return None
            if page.get("page_error"):raise RuntimeError("Search page failed")
            if pending is not None:
                previous=await_page(pending)
                if previous is None:return None
                consume(previous)
            if pool:pending=pool.submit(enrich,page)
            else:consume(page)
            cursor=page.get("next_cursor")
            if not cursor:break
            if cursor in seen:raise RuntimeError("Repeated cursor")
            seen.add(cursor)
            until=started+max(.1,page.get("delay_ms",650)/1000)
            while time.monotonic()<until:
                if stopped():return None
                flush()
                time.sleep(min(.2,max(0,until-time.monotonic())))
        if pending is not None:
            previous=await_page(pending)
            if previous is None:return None
            consume(previous)
    finally:
        if pool:pool.shutdown(wait=True,cancel_futures=True)
    flush(force=True)
    report("finalizing")
    return {"state":"done","items":list(found.values()) if config.get("api_order") else sort_fn(found.values(),config),"scanned":scanned}

def request_handover(db):
    # Signal only the current owner, never delete or overwrite its lease.
    return db.eval("""
    local owner=redis.call('GET',KEYS[1])
    if not owner then return 0 end
    redis.call('SET',KEYS[2],owner,'EX',180)
    return 1
    """,2,P+"lock",P+"handover")

def owned_move(db,lock,source,dest,side,to_side):
    # A worker whose lease has expired cannot claim or recover work.
    return db.eval("""
    if redis.call('GET',KEYS[1])~=ARGV[1] or redis.call('GET',KEYS[2])==ARGV[1] then return false end
    return redis.call('LMOVE',KEYS[3],KEYS[4],ARGV[2],ARGV[3])
    """,4,P+"lock",P+"handover",P+source,P+dest,lock.local.token,side,to_side)

def owned_remove(db,lock,entry):
    return db.eval("""
    if redis.call('GET',KEYS[1])~=ARGV[1] then return 0 end
    return redis.call('LREM',KEYS[2],1,ARGV[2])
    """,2,P+"lock",P+"processing",lock.local.token,entry)

def acquire_worker_lock(db, wait_timeout=180):
    # A replaced Kaggle session can leave its 120-second lease behind.
    lock=db.lock(P+"lock",timeout=120,sleep=3,thread_local=False)
    if not lock.acquire(blocking=False):
        request_handover(db)
        print("Requested previous worker shutdown; waiting for lease release",flush=True)
        if not lock.acquire(blocking=True,blocking_timeout=wait_timeout):
            raise RuntimeError("Previous worker still holds its lease; refusing concurrent search")
    return lock

def serve(db,runtime=11*3600):
    import os, threading, signal
    from app import _discover_poly_page,discovery_config,discovery_sort,enrich_poly_categories
    if db is None:raise RuntimeError("Redis configuration missing")
    db.ping()
    print("Redis connected",flush=True)
    revision=os.getenv("MARKETLAB_WORKER_REVISION","unknown")
    lock=acquire_worker_lock(db)
    stop=threading.Event()
    if threading.current_thread() is threading.main_thread():
        signal.signal(signal.SIGTERM,lambda *_:stop.set())
        signal.signal(signal.SIGINT,lambda *_:stop.set())
    def refresh():
        return db.eval("""
        if redis.call('GET',KEYS[1])~=ARGV[1] or redis.call('GET',KEYS[4])==ARGV[1] then return 0 end
        redis.call('EXPIRE',KEYS[1],120)
        redis.call('SET',KEYS[2],'1','EX',90)
        redis.call('SET',KEYS[3],ARGV[2],'EX',90)
        return 1
        """,4,P+"lock",P+"ready",P+"revision",P+"handover",lock.local.token,revision)
    def renew():
        while not stop.wait(40):
            try:
                if not refresh():
                    stop.set();return
            except Exception as exc:
                print("Heartbeat failed:",type(exc).__name__,flush=True)
                stop.set();return
    thread=threading.Thread(target=renew,daemon=True)
    deadline=time.monotonic()+runtime
    try:
        if not refresh():raise RuntimeError("Worker lost its lease before startup")
        print("Worker ready; revision:",revision,flush=True)
        thread.start()
        # Recover jobs left by the previous worker.
        while owned_move(db,lock,"processing","queue","RIGHT","LEFT"):
            if stop.is_set():return
        while not stop.is_set() and time.monotonic()<deadline:
            entry=owned_move(db,lock,"queue","processing","LEFT","RIGHT")
            if not entry:
                stop.wait(15)
                continue
            k=key(entry);raw=db.get(k+":input")
            if not raw or db.exists(k+":cancel") or db.exists(k+":result"):
                owned_remove(db,lock,entry)
                continue
            last_check=0.0
            cancelled=False
            def stopped():
                nonlocal last_check,cancelled
                now=time.monotonic()
                if stop.is_set() or now>=deadline or cancelled:return True
                if now-last_check>=2:
                    lease,cancelled=db.eval("""
                    if redis.call('GET',KEYS[1])~=ARGV[1] or redis.call('GET',KEYS[2])==ARGV[1] then return {0,0} end
                    return {1,redis.call('EXISTS',KEYS[3])}
                    """,3,P+"lock",P+"handover",k+":cancel",lock.local.token)
                    if not lease:stop.set();return True
                    cancelled=bool(cancelled)
                    last_check=now
                return cancelled
            try:
                data=json.loads(raw)
                last_report=-1e9
                def publish(p):
                    nonlocal last_report
                    now=time.monotonic()
                    if p["stage"]=="scanning" and now-last_report<2:return
                    try:
                        db.eval("""
                        if redis.call('GET',KEYS[1])==ARGV[1] and redis.call('EXISTS',KEYS[2])==0 and redis.call('EXISTS',KEYS[3])==1 then
                            redis.call('SET',KEYS[4],ARGV[2],'EX',ARGV[3])
                        end
                        """,4,P+"lock",k+":cancel",k+":input",k+":progress",lock.local.token,json.dumps(p),TTL)
                        last_report=now
                    except Exception:pass # Telemetry must not interrupt search.
                def publish_batch(items):
                    db.eval("""
                    if redis.call('GET',KEYS[1])==ARGV[1] and redis.call('EXISTS',KEYS[2])==0 and redis.call('EXISTS',KEYS[3])==1 then
                        redis.call('RPUSH',KEYS[4],ARGV[2])
                        redis.call('EXPIRE',KEYS[4],ARGV[3])
                    end
                    """,4,P+"lock",k+":cancel",k+":input",k+":batches",lock.local.token,encode_result(items),TTL)
                result=scan(**data,batch=publish_batch,enrich_fn=enrich_poly_categories,progress=publish,stopped=stopped,page_fn=_discover_poly_page,sort_fn=discovery_sort,config=discovery_config(data["filters"],"polymarket"))
                if result is None:
                    if cancelled:
                        owned_remove(db,lock,entry)
                    continue
                encoded=encode_result(result)
            except Exception as exc:
                cause=getattr(exc,"__cause__",None) or getattr(exc,"__context__",None)
                print("Search failed:",type(exc).__name__,"HTTP",getattr(exc,"status_code",None),"cause",type(cause).__name__,flush=True)
                encoded=json.dumps({"state":"error","detail":"Kaggle search failed; partial results may be incomplete"})
            if not stopped():
                db.eval("""
                if redis.call('GET',KEYS[1])~=ARGV[1] then return 0 end
                if redis.call('EXISTS',KEYS[2])==0 and redis.call('EXISTS',KEYS[3])==1 then
                    redis.call('SET',KEYS[4],ARGV[2],'EX',ARGV[3])
                end
                redis.call('LREM',KEYS[5],1,ARGV[4])
                return 1
                """,5,P+"lock",k+":cancel",k+":input",k+":result",P+"processing",lock.local.token,encoded,TTL,entry)
    finally:
        stop.set()
        if thread.ident is not None:thread.join(timeout=5)
        db.eval("""
        if redis.call('GET',KEYS[1])==ARGV[1] then
            redis.call('DEL',KEYS[1],KEYS[2],KEYS[3])
            if redis.call('GET',KEYS[4])==ARGV[1] then redis.call('DEL',KEYS[4]) end
        end
        """,4,P+"lock",P+"ready",P+"revision",P+"handover",lock.local.token)

if __name__=="__main__":
    import os
    os.environ["MARKETLAB_KAGGLE_FAST"]="1"
    from app import shared_store
    serve(shared_store())
