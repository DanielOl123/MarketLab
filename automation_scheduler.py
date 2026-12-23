"""Scheduler orchestration; call only from an authenticated worker endpoint."""
import hashlib
import math
import os
import time
import requests
from automation import scan
from telegram_bot import send_signal

def reset_timer(db, interval, target_path='/api/automation/scan'):
    import uuid
    base=os.environ.get('QSTASH_URL','https://qstash-eu-central-1.upstash.io').rstrip('/')
    headers={'Authorization':'Bearer '+os.environ['QSTASH_TOKEN']}
    with db.lock('marketlab:automation:timer-lock',timeout=40,blocking_timeout=20):
        old=db.get('marketlab:automation:timer-message')
        token=uuid.uuid4().hex
        if interval is not None:
            due=math.ceil(time.time()+interval*60)
            target=os.environ['MARKETLAB_AUTOMATION_URL'].rstrip('/')+target_path
            response=requests.post(base+'/v2/publish/'+target,headers={**headers,'Upstash-Not-Before':str(due),'Content-Type':'application/json'},json={'timer':token},timeout=(5,10))
            response.raise_for_status()
            db.mset({'marketlab:automation:timer-message':response.json()['messageId'],'marketlab:automation:timer-token':token,'marketlab:automation:next-scan':due})
        else:
            db.delete('marketlab:automation:timer-message','marketlab:automation:timer-token','marketlab:automation:next-scan')
        if old:
            response=requests.delete(base+'/v2/messages/'+old,headers=headers,timeout=(5,10))
            if response.status_code not in (404,409):response.raise_for_status()

def publish_recheck(due, *, now=None, post=requests.post):
    now = time.time() if now is None else now
    token = os.environ['QSTASH_TOKEN']
    destination = os.environ['MARKETLAB_AUTOMATION_URL'].rstrip('/') + '/api/automation/recheck'
    base = os.environ.get('QSTASH_URL', 'https://qstash-eu-central-1.upstash.io').rstrip('/')
    # Batch candidates by second to limit messages and avoid one job per position.
    slot = math.ceil(due)
    dedup = hashlib.sha256(f'recheck:{slot}'.encode()).hexdigest()
    try:
        response = post(base + '/v2/publish/' + destination,
            headers={'Authorization': 'Bearer ' + token,
                     'Upstash-Not-Before': str(slot),
                     'Upstash-Deduplication-Id': dedup,
                     'Content-Type': 'application/json'},
            json={'slot': slot}, timeout=(5, 15))
        response.raise_for_status()
    except requests.RequestException:
        raise RuntimeError('QStash publish failed') from None
    return slot

def run_cycle(db, *, schedule=True, clock=time.time, manual=False):
    # A full fresh scan revalidates filters, prices and market status.
    from automation_preferences import preferences
    prefs = preferences(db)
    session=db.get('marketlab:automation:started')
    generation=db.get('marketlab:automation:manual-generation')
    def active():
        return db.get('marketlab:automation:enabled')=='1' and db.get('marketlab:automation:started')==session and not db.get('marketlab:automation:manual-owner') and db.get('marketlab:automation:manual-generation')==generation
    if not manual and not active(): return {'stopped':True}
    db.set('marketlab:automation:stage','scanning')
    result = scan(db, clock=clock)
    if result.get('stopped') or not active(): return {'stopped':True}
    db.set('marketlab:automation:stage','filtering')
    sent = 0
    scheduled = 0
    slots = set()
    for signal in result['candidates']:
        if not active(): break
        now = clock()
        if signal['due_at'] <= now < signal['end_at']:
            db.set('marketlab:automation:stage','sending')
            sent += send_signal(db, signal, now=now, dedup=prefs['dedup']) == 'sent'
            db.hset('marketlab:automation:progress','sent',sent)
        elif schedule and prefs['delay'] and now < signal['due_at'] < now + prefs['interval_minutes']*60:
            slot = math.ceil(signal['due_at'])
            if slot >= signal['end_at']:
                continue
            slots.add(slot)
    for slot in sorted(slots):
        if not active(): break
        db.set('marketlab:automation:stage','scheduling')
        publish_recheck(slot, now=clock())
        scheduled += 1
        db.hset('marketlab:automation:progress','scheduled',scheduled)
    return {'scanned': result['scanned'], 'sent': sent, 'scheduled_slots': len(slots)}
