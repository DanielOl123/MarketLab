"""Read-only candidate scanner; notification delivery is intentionally separate."""
import time
import os
import json
import requests
from redis import Redis
import logging
from app import (get, poly_tradeable, poly_end_date, discovery_time,
                 poly_remaining_start, poly_end_priority, poly_discovery_volume,
                 poly_discovery_spread, outcome_prices, poly_event_url)

log = logging.getLogger(__name__)
DEFAULT_FILTERS = dict(volume=10000, end=1, price=[5,95], spread=3)

def candidates(filters=None, now=None):
    filters = DEFAULT_FILTERS if filters is None else filters
    now = time.time() if now is None else now
    cursor = None
    seen = set()
    rows = []
    while True:
        params = dict(closed='false', limit=100)
        if cursor:
            params['after_cursor'] = cursor
        page = get('https://gamma-api.polymarket.com/markets/keyset', params)
        for m in page['markets']:
            if not poly_tradeable(m):
                continue
            mid = str(m.get('id') or '')
            if not mid or mid in seen:
                continue
            seen.add(mid)
            end = discovery_time(poly_end_date(m))
            event = next((e for e in (m.get('events') or []) if isinstance(e, dict)), {})
            start_value, source = poly_remaining_start(event, m)
            start = discovery_time(start_value)
            if end is None or start is None or start >= end:
                log.warning('Missing reliable timing for market %s', mid)
                continue
            if end <= now:
                continue
            volume = poly_discovery_volume(m)
            spread = poly_discovery_spread(m)
            if 'end' in filters and end-now > filters['end']*86400:
                continue
            if 'volume' in filters and (volume is None or volume < filters['volume']):
                continue
            if 'spread' in filters and (spread is None or spread > filters['spread']):
                continue
            prices = outcome_prices(m)
            if 'price' in filters and not any(p is not None and filters['price'][0] <= p*100 <= filters['price'][1] for p in prices):
                continue
            priority = poly_end_priority(event,m,now,filters.get('end',1))
            rows.append(dict(market_id=mid, start=start, end=end, start_source=source,
                             threshold=end-(end-start)*0.1, volume=volume, spread=spread,
                             priority=priority[0] if priority else None,
                             question=m.get('question'), prices=prices, url=poly_event_url(m,event)))
        nxt = page.get('next_cursor')
        if not nxt:
            break
        if nxt == cursor:
            raise RuntimeError('Repeated market cursor')
        cursor = nxt
    return sorted(rows, key=lambda r: (r['priority'] is None, r['priority'] or 0, r['end']))

def main():
    db = Redis.from_url(os.environ['MARKETLAB_SCANNER_REDIS'], decode_responses=True)
    raw = db.get('marketlab:telegram:filters')
    filters = json.loads(raw) if raw else DEFAULT_FILTERS
    now = time.time()
    for row in candidates(filters, now):
        if not row['threshold'] <= time.time() < row['end']:
            continue
        key = 'marketlab:telegram:sent:' + row['market_id']
        if not db.set(key, 'pending', nx=True, ex=86400*7):
            continue
        message = (f"{row['question']}\nPrices: {row['prices']}\n"
                   f"Volume 24h: {row['volume']} USD | Spread: {row['spread']} cents\n"
                   f"Remaining: {int((row['end']-time.time())/60)} min\n{row['url']}")
        try:
            response = requests.post('https://api.telegram.org/bot'+os.environ['TELEGRAM_BOT_TOK']+'/sendMessage',
                json={'chat_id':os.environ['TELEGRAM_CHAT_ID'],'text':message},timeout=15)
            if not response.ok or not response.json().get('ok'):
                raise RuntimeError('Telegram rejected message')
        except Exception:
            # Keep the claim on ambiguous network failure to avoid duplicate messages.
            log.error('Delivery uncertain for market %s', row['market_id'])
            continue
        db.set(key,'sent',ex=86400*7)

if __name__ == '__main__':
    logging.basicConfig(level=logging.INFO)
    main()
