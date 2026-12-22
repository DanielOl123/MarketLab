import json
import time
import math
from app import discovery_config, merge_market_discovery, discovery_time, discovery_sort
from automation import notification_for_metrics
from automation_preferences import preferences

def collect(db,search_id,q,filters,cursor,result):
    if db.get('marketlab:automation:manual-generation')!=search_id:return None
    key='marketlab:automation:manual:'+search_id
    session=db.get('marketlab:automation:started')
    if not cursor:
        state={'search_id':search_id,'session':session,'q':q,'filters':filters,'cursor':'','events':{}}
    else:
        raw=db.get(key)
        if not raw:return None
        state=json.loads(raw)
    if state['cursor']!=cursor or state['q']!=q or state['filters']!=filters:return None
    config=discovery_config(filters,'polymarket')
    for item in result['items']:
        eid=item.get('group_key') or item['event_id']
        state['events'][eid]=merge_market_discovery(state['events'].get(eid),item,config)
    state['cursor']=result['next_cursor']
    if state['cursor']:
        db.set(key,json.dumps(state),ex=1800)
        return None
    db.delete(key)
    if db.get('marketlab:automation:manual-owner')==search_id:db.delete('marketlab:automation:manual-owner')
    if db.get('marketlab:automation:enabled')=='1':
        from automation_scheduler import reset_timer
        try:reset_timer(db,preferences(db)['interval_minutes'])
        except Exception:pass
    return state if db.get('marketlab:automation:enabled')=='1' else None

def notify(db,state):
    from telegram_bot import send_signal
    from automation_scheduler import publish_recheck
    prefs=preferences(db)
    config=discovery_config(state['filters'],'polymarket')
    def active():
        return db.get('marketlab:automation:enabled')=='1' and db.get('marketlab:automation:manual-generation')==state.get('search_id')
    events=list(state['events'].values())
    if not config.get('api_order'):events=discovery_sort(events,config)
    slots=set()
    for event in events:
        if not active():return
        ready=None
        for contract in event['contracts']:
            m=contract['discovery_metrics']
            now=time.time()
            window=notification_for_metrics(m,now,prefs['remaining_percent']/100,event.get('discovery_metrics'))
            if not window:continue
            if window['ready'] and contract['positions']:
                p=contract['positions'][0]
                ready={'event_id':event.get('group_key') or event['event_id'],'event_label':event['label'],'event_metrics':event['discovery_metrics'],'matching_contract':event.get('matching_contract'),'contracts':event['contracts'],'filters':config['filters'],'position_id':str(p['id']),'market_id':contract['market_id'],'question':contract['question'],'outcome':p.get('outcome'),'price':p.get('price'),'url':p.get('market_url'),**window}
            elif prefs['delay'] and now<window['due_at']<now+prefs['interval_minutes']*60 and math.ceil(window['due_at'])<window['end_at']:
                slots.add(math.ceil(window['due_at']))
        if ready and active():send_signal(db,ready,now=time.time(),dedup=prefs['dedup'])
    for slot in sorted(slots):
        if not active():return
        pass # Periodic timer revalidates signals; no extra wakeups.
