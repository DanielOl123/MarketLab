"""Read-only automation scanner. No notifications or scheduling side effects."""
import json
import time
from app import (shared_store, discovery_config, poly_discovery_page, discovery_sort, merge_market_discovery,
                 discovery_time, discovery_memory_delay, enrich_poly_categories, discovery_market_mode)

FILTER_KEY = 'ml4-discovery-v2-polymarket'
LEGACY_KEY = 'ml4-discovery-v1-polymarket'
SETTINGS_KEY = 'marketlab:ui:v1'

def load_config(db, prefs=None):
    owner = db.get('marketlab:automation:owner-config')
    if owner:
        return discovery_config(json.loads(owner)['payload'], 'polymarket')
    raw = db.hget(SETTINGS_KEY, FILTER_KEY) or db.hget(SETTINGS_KEY, LEGACY_KEY)
    if not raw:
        raise ValueError('Save Polymarket filters in Market Lab first')
    saved = json.loads(raw)
    filters = {}
    for key, value in saved['filters'].items():
        if key == 'category':
            filters[key] = value
        elif key == 'price':
            filters[key] = [float(v) for v in value]
        else:
            filters[key] = float(value)
    return discovery_config(json.dumps({'filters': filters,
        'sort': saved.get('sort','time_remaining'), 'direction': saved.get('direction','asc'), 'sorts': saved.get('sorts'), 'api_order': saved.get('sort','time_remaining')!='time_remaining'}), 'polymarket')

def notification_window(start, end, now, fraction=0.1):
    if not 0 < fraction <= 1:
        raise ValueError('Invalid notification fraction')
    if start is None or end is None or not start < end or now >= end:
        return None
    due = end - (end - start) * fraction
    return {'due_at': due, 'end_at': end, 'ready': now >= due}

def notification_for_metrics(metrics, now, fraction=0.1, event_metrics=None):
    from search_progress import live_remaining
    event_metrics=event_metrics or {}
    status=metrics.get('notification_status') or metrics.get('priority_label') or 'Upcoming'
    if status in ('Awaiting Resolution','Overdue'):
        return {'due_at':now,'end_at':now+86400,'ready':True}
    if status=='Live':
        remaining=live_remaining(metrics)
        if remaining is None or remaining>fraction*100:return None
        return {'due_at':now,'end_at':now+86400,'ready':True}
    if metrics.get('live_capable') or event_metrics.get('live_capable'):
        return None
    return notification_window(discovery_time(metrics.get('start_date')),discovery_time(metrics.get('end_date')),now,fraction)

def scan(db=None, *, clock=time.time, sleep=time.sleep, max_pages=2000):
    db = db if db is not None else shared_store()
    from automation_preferences import preferences
    prefs = preferences(db)
    session=db.get('marketlab:automation:started')
    def active():
        return db.get('marketlab:automation:enabled')=='1' and db.get('marketlab:automation:started')==session
    generation=db.get('marketlab:automation:manual-generation')
    def preempted():
        return bool(db.get('marketlab:automation:manual-owner')) or db.get('marketlab:automation:manual-generation')!=generation
    config = load_config(db, prefs)
    owner=db.get('marketlab:automation:owner-config')
    query=json.loads(owner)['q'] if owner else json.loads(db.hget(SETTINGS_KEY,'ml4-automationSearchQuery') or '""')
    if query: config['api_order']=False
    snapshot_key='marketlab:automation:search-result'
    run_id=str(time.time_ns())
    def snapshot(state):
        db.set(snapshot_key,json.dumps({'session':session,'run_id':run_id,'state':state,'q':query,'config':config,'items':list(events.values()),'scanned':scanned,'scan_unit':'contracts' if discovery_market_mode(query,config) else 'events','updated':clock()}),ex=86400)
    cursor = ''
    seen = set()
    candidates = {}
    events = {}
    scanned = 0
    reported = 0
    snapshot('scanning')
    for page in range(max_pages):
        if preempted() or (owner and not active()):return {'stopped':True,'scanned':scanned,'candidates':[]}
        now = clock()
        from app import _poly_discovery_lock
        with _poly_discovery_lock:
            if preempted() or (owner and not active()):return {'stopped':True,'scanned':scanned,'candidates':[]}
            items, next_cursor, count = poly_discovery_page(query, config, cursor, now)
        if preempted() or (owner and not active()):return {'stopped':True,'scanned':scanned,'candidates':[]}
        items=enrich_poly_categories(items)
        scanned += count
        for item in items:
            eid=item.get('group_key') or item['event_id']
            events[eid]=merge_market_discovery(events.get(eid),item,config)
            for contract in item['contracts']:
                metrics = contract['discovery_metrics']
                window = notification_for_metrics(metrics, clock(), prefs['remaining_percent']/100, item.get('discovery_metrics'))
                if window is None:
                    continue
                for pos in contract['positions']:
                    key = str(eid)+':'+str(pos['id'])
                    candidates[key] = {'position_id': str(pos['id']),
                        'market_id': contract['market_id'], 'event_id': eid,
                        'question': contract['question'], 'outcome': pos.get('outcome'),
                        'price': pos.get('price'), 'url': pos.get('market_url'),
                        'start_source': metrics.get('start_source'), **window}
        if not next_cursor or clock()-reported>=5:
            db.hset('marketlab:automation:progress',mapping={'scanned':scanned,'events':len(events),'positions':len({p['id'] for e in events.values() for c in e['contracts'] for p in c['positions']}),'pages':page+1})
            snapshot('scanning' if next_cursor else 'complete')
            reported=clock()
        if not next_cursor:
            ordered=discovery_sort(events.values(),config) if not config.get('api_order') else list(events.values())
            raw_sort=db.hget(SETTINGS_KEY,'ml4-resultSortPreferences')
            sort=json.loads(raw_sort) if raw_sort else {}
            ranks={'Awaiting Resolution':0,'Live':1,'Overdue':2,'Upcoming':3}
            def rank(e):
                return ranks.get(e['discovery_metrics'].get('priority_label'),4)
            field=sort.get('key','priority')
            direction=sort.get('direction','asc')
            def metric(e):
                m=e['discovery_metrics']
                if field=='original': return None
                if field=='priority' and rank(e)==1:
                    from search_progress import live_remaining
                    return live_remaining(m)
                if field in ('priority','end'): return discovery_time(m.get('end_date'))
                if field=='price':
                    prices=[p['price'] for c in e['contracts'] for p in c['positions'] if isinstance(p.get('price'),(int,float))]
                    return (min(prices) if direction=='asc' else max(prices)) if prices else None
                return m.get(field)
            ordered.sort(key=lambda e: (metric(e) is None, (metric(e) or 0)*(1 if direction=='asc' else -1)))
            ordered.sort(key=rank)
            order={(e.get('group_key') or e['event_id']):i for i,e in enumerate(ordered)}
            for signal in candidates.values():
                event=events[signal['event_id']]
                signal['event_label']=event['label']
                signal['event_metrics']=event['discovery_metrics']
                signal['matching_contract']=event.get('matching_contract')
                signal['contracts']=event['contracts']
                signal['filters']=config['filters']
            return {'complete': True, 'scanned': scanned, 'pages': page + 1,
                    'candidates': sorted(candidates.values(),key=lambda x:order[x['event_id']])}
        if next_cursor in seen:
            raise RuntimeError('Repeated scanner cursor')
        seen.add(next_cursor)
        cursor = next_cursor
        sleep(discovery_memory_delay() / 1000)
    raise RuntimeError('Scan page limit exceeded; scan incomplete')

if __name__ == '__main__':
    result = scan()
    print(json.dumps({k: v for k, v in result.items() if k != 'candidates'} |
                     {'matches': len(result['candidates'])}))
