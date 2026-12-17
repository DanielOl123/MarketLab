"""Read-only, bounded build-time capability probe for Gamma keyset sorting."""
from pathlib import Path
import json,time,requests,threading
from concurrent.futures import ThreadPoolExecutor
from itertools import permutations
from datetime import datetime,timezone
from app import POLY_API_SORT,poly_api_sort_vector,poly_api_order_compare
url='https://gamma-api.polymarket.com/markets/keyset'
local=threading.local()
now=datetime.now(timezone.utc).isoformat()
def check(keys,asc):
    order=','.join(POLY_API_SORT[k] for k in keys)
    try:
        if not hasattr(local,'session'):local.session=requests.Session()
        r=local.session.get(url,params={'closed':'false','end_date_min':now,'order':order,'ascending':str(asc).lower(),'limit':30},timeout=(2,3))
        if r.status_code!=200:raise ValueError('HTTP '+str(r.status_code))
        if r.headers.get('X-Order-Fallback'):raise ValueError('fallback '+str(r.headers['X-Order-Fallback'])[:100])
        rows=r.json()['markets']
        if len(rows)<2:raise ValueError('insufficient sample')
        vals=[poly_api_sort_vector(m,keys) for m in rows]
        if any(poly_api_order_compare(a,b)*(1 if asc else -1)>0 for a,b in zip(vals,vals[1:])):raise ValueError('inconsistent ordering')
        if not any(poly_api_order_compare(a,b)!=0 for a,b in zip(vals,vals[1:])):raise ValueError('no distinguishable sort values')
        if len(keys)>1 and not any(a[:-1]==b[:-1] and None not in a and None not in b and a[-1]!=b[-1] for a,b in zip(vals,vals[1:])):raise ValueError('secondary field unverified (no differing ties)')
        print(f'API SORT PASS {order} {asc} ({len(rows)} rows)',flush=True)
        return True
    except Exception as exc:
        print(f'API SORT NOT VERIFIED {order} {asc}: {type(exc).__name__}: {exc}',flush=True)
        return False
def both(keys):
    a=check(keys,True)
    b=check(keys,False)
    return list(keys) if a and b else None
def write(fields,combos):
    Path('static/poly-sort-capabilities.js').write_text('globalThis.MARKETLAB_POLY_SORT_FIELDS='+json.dumps(fields)+';\nglobalThis.MARKETLAB_POLY_SORT_COMBOS='+json.dumps(combos)+';\n')
with ThreadPoolExecutor(max_workers=4) as pool:
    verified=[r[0] for r in pool.map(both,[(key,) for key in POLY_API_SORT]) if r]
    if not verified:
        verified=['end']
        print('API SORT conservative default End; current verification inconclusive',flush=True)
    combos=[[k] for k in verified]
    write(verified,combos)
    print('API SORT ENABLED: '+','.join(verified),flush=True)
    # Test every ordered pair of individually verified fields in both directions.
    pairs=[r for r in pool.map(both,permutations(verified,2)) if r]
    combos+=pairs
    write(verified,combos)
    print('API SORT VERIFIED PAIRS: '+json.dumps(pairs),flush=True)
    # Only extend verified prefixes, never offer an untested combination.
    for n in range(3,len(verified)+1):
        candidates=[tuple(r+[k]) for r in combos if len(r)==n-1 for k in verified if k not in r]
        if not candidates:break
        passed=[r for r in pool.map(both,candidates[:30]) if r]
        if not passed:break
        combos+=passed;write(verified,combos)
    print('API SORT VERIFIED COMBINATIONS: '+json.dumps(combos),flush=True)

# Check the actual Gamma event streams used by End, without making build availability depend on a live match.
from app import get,event_end_timing
from datetime import timedelta
for phase in ('live','upcoming','deadline'):
    try:
        stamp=datetime.now(timezone.utc)
        params={'closed':'false','limit':10,'order':'id','ascending':'true'}
        if phase=='live':params['live']='true'
        elif phase=='upcoming':
            params['start_time_min']=stamp.isoformat()
            params['start_time_max']=(stamp+timedelta(days=2)).isoformat()
        else:
            params['end_date_min']=stamp.isoformat()
            params['end_date_max']=(stamp+timedelta(days=2)).isoformat()
        response=get('https://gamma-api.polymarket.com/events/keyset',params)
        events=response['events']
        expected='Live' if phase=='live' else 'Upcoming'
        matched=[e for e in events if (event_end_timing(e,stamp.timestamp()) or {}).get('event_status')==expected]
        print(f'EVENT END API PROBE {phase}: {len(events)} returned, {len(matched)} usable, cursor={bool(response.get("next_cursor"))}',flush=True)
        if matched:
            e=matched[0];print(f'EVENT END API SAMPLE {phase}: event={e.get("id")} status={expected} estimated={event_end_timing(e,stamp.timestamp())["estimated_end"]}',flush=True)
    except Exception as exc:
        print(f'EVENT END API PROBE {phase} UNAVAILABLE: {type(exc).__name__}: {exc}',flush=True)

# Exercise real event discovery and matching for each category, not synthetic tags.
from app import CATEGORY_ALIASES,discovery_categories,poly_discovery_contracts,discovery_config
def probe_category(category):
    try:
        # Gamma tags have stable numeric IDs; aliases vary across category taxonomies.
        stamp=datetime.now(timezone.utc)
        now=stamp.timestamp()
        cfg=discovery_config(json.dumps({'api_order':True,'event_end_sort':True,'filters':{'category':category},'sort':'end','direction':'asc'}),'polymarket')
        for slug in [category]+sorted(CATEGORY_ALIASES[category]-{category}):
            try:tag=get('https://gamma-api.polymarket.com/tags/slug/'+slug)
            except Exception:continue
            if not isinstance(tag,dict) or not str(tag.get('id','')).isdigit():continue
            params={'closed':'false','limit':100,'tag_id':str(tag['id']),'end_date_min':stamp.isoformat(),'order':'endDate','ascending':'true'}
            for i in range(3):
                response=get('https://gamma-api.polymarket.com/events/keyset',params)
                for event in response['events']:
                    timing=event_end_timing(event,now)
                    if timing and poly_discovery_contracts(event,cfg,now):
                        return f'CATEGORY END REAL API PASS {category}: id={event.get("id")} status={timing["event_status"]} start_present={bool(event.get("startTime"))} end={timing["end_date"]} title={str(event.get("title",""))[:90]}'
                cursor=response.get('next_cursor')
                if not cursor:break
                params['after_cursor']=cursor
        return f'CATEGORY END REAL API NOT CONFIRMED {category}: no eligible tagged sample in checked pages'
    except Exception as exc:return f'CATEGORY END REAL API UNAVAILABLE {category}: {type(exc).__name__}: {exc}'
with ThreadPoolExecutor(max_workers=7) as pool:
    for result in pool.map(probe_category,CATEGORY_ALIASES):print(result,flush=True)
