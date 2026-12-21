import json
import time
import math
from app import discovery_config, merge_market_discovery, discovery_time, discovery_sort
from automation import notification_window
from automation_preferences import preferences

def collect(db,search_id,q,filters,cursor,result):
    key='marketlab:automation:manual:'+search_id
    session=db.get('marketlab:automation:started')
    if db.get('marketlab:automation:enabled')!='1' or not session:return None
    if not cursor:
        state={'session':session,'q':q,'filters':filters,'cursor':'','events':{}}
    else:
        raw=db.get(key)
        if not raw:return None
        state=json.loads(raw)
    if state['session']!=session or state['cursor']!=cursor or state['q']!=q or state['filters']!=filters:return None
    config=discovery_config(filters,'polymarket')
    for item in result['items']:
        eid=item.get('group_key') or item['event_id']
        state['events'][eid]=merge_market_discovery(state['events'].get(eid),item,config)
    state['cursor']=result['next_cursor']
    if state['cursor']:
        db.set(key,json.dumps(state),ex=1800)
        return None
    db.delete(key)
    return state

def notify(db,state):
    from telegram_bot import send_signal
    from automation_scheduler import publish_recheck
    prefs=preferences(db)
    config=discovery_config(state['filters'],'polymarket')
    def active():
        return db.get('marketlab:automation:enabled')=='1' and db.get('marketlab:automation:started')==state['session']
    events=list(state['events'].values())
    if not config.get('api_order'):events=discovery_sort(events,config)
    slots=set()
    for event in events:
        if not active():return
        ready=None
        for contract in event['contracts']:
            m=contract['discovery_metrics']
            now=time.time()
            window=notification_window(discovery_time(m.get('start_date')),discovery_time(m.get('end_date')),now,prefs['remaining_percent']/100)
            if not window:continue
            if window['ready'] and contract['positions']:
                p=contract['positions'][0]
                ready={'event_id':event.get('group_key') or event['event_id'],'event_label':event['label'],'contracts':event['contracts'],'filters':config['filters'],'position_id':str(p['id']),'market_id':contract['market_id'],'question':contract['question'],'outcome':p.get('outcome'),'price':p.get('price'),'url':p.get('market_url'),**window}
            elif prefs['delay'] and now<window['due_at']<now+prefs['interval_minutes']*60 and math.ceil(window['due_at'])<window['end_at']:
                slots.add(math.ceil(window['due_at']))
        if ready and active():send_signal(db,ready,now=time.time(),dedup=prefs['dedup'])
    for slot in sorted(slots):
        if not active():return
        publish_recheck(slot)
