"""Read-only automation scanner. No notifications or scheduling side effects."""
import json
import time
from app import (shared_store, discovery_config, poly_market_discovery_page,
                 discovery_time, discovery_memory_delay)

FILTER_KEY = 'ml4-discovery-v2-polymarket'
LEGACY_KEY = 'ml4-discovery-v1-polymarket'
SETTINGS_KEY = 'marketlab:ui:v1'

def load_config(db, prefs=None):
    raw = db.hget(SETTINGS_KEY, FILTER_KEY) or db.hget(SETTINGS_KEY, LEGACY_KEY)
    if prefs and prefs['sync'] != 'auto':
        raw = db.get('marketlab:automation:filters')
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
        'sort': 'volume', 'direction': 'desc'}), 'polymarket')

def notification_window(start, end, now, fraction=0.1):
    if not 0 < fraction <= 1:
        raise ValueError('Invalid notification fraction')
    if start is None or end is None or not start < end or now >= end:
        return None
    due = end - (end - start) * fraction
    return {'due_at': due, 'end_at': end, 'ready': now >= due}

def scan(db=None, *, clock=time.time, sleep=time.sleep, max_pages=2000):
    db = db if db is not None else shared_store()
    from automation_preferences import preferences
    prefs = preferences(db)
    config = load_config(db, prefs)
    cursor = ''
    seen = set()
    candidates = {}
    scanned = 0
    for page in range(max_pages):
        now = clock()
        items, next_cursor, count = poly_market_discovery_page(config, cursor, now)
        scanned += count
        for item in items:
            for contract in item['contracts']:
                metrics = contract['discovery_metrics']
                window = notification_window(discovery_time(metrics.get('start_date')),
                    discovery_time(metrics.get('end_date')), clock(), prefs['remaining_percent']/100)
                if window is None:
                    continue
                for pos in contract['positions']:
                    key = str(pos['id'])
                    candidates[key] = {'position_id': key,
                        'market_id': contract['market_id'], 'event_id': item['event_id'],
                        'question': contract['question'], 'outcome': pos.get('outcome'),
                        'price': pos.get('price'), 'url': pos.get('market_url'),
                        'start_source': metrics.get('start_source'), **window}
        if not next_cursor:
            return {'complete': True, 'scanned': scanned, 'pages': page + 1,
                    'candidates': list(candidates.values())}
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
