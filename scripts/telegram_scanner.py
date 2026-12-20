"""Read-only candidate scanner; notification delivery is intentionally separate."""
import time
import logging
from app import (get, poly_tradeable, poly_end_date, discovery_time,
                 poly_remaining_start, poly_end_priority, poly_discovery_volume,
                 poly_discovery_spread, outcome_prices)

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
            event = next((e for e in m.get('events', []) if isinstance(e, dict)), {})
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
                             priority=priority[0] if priority else None))
        nxt = page.get('next_cursor')
        if not nxt:
            break
        if nxt == cursor:
            raise RuntimeError('Repeated market cursor')
        cursor = nxt
    return sorted(rows, key=lambda r: (r['priority'] is None, r['priority'] or 0, r['end']))

if __name__ == '__main__':
    logging.basicConfig(level=logging.INFO)
    print('Candidates:', len(candidates()))
