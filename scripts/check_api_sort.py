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


# Verify actual discovery cards with the same native API used by the browser.
from app import discover_poly,poly_category_lookup
try:
    cfg=json.dumps({'api_order':True,'filters':{'end':2,'volume':10000},'sort':'end','direction':'asc'})
    cursor=''
    known=unknown=0
    categories=set()
    for _ in range(5):
        page=discover_poly('',cfg,cursor,include_categories=True)
        for item in page['items']:
            label=item.get('category','Unknown')
            if label=='Unknown':unknown+=1
            else:
                known+=1;categories.add(label)
                if known<=8:print(f'CATEGORY TAG REAL CARD id={item["event_id"]} category={label}',flush=True)
        cursor=page['next_cursor']
        if not cursor or known>=12:break
    print(f'CATEGORY TAG REAL DISCOVERY known={known} unknown={unknown} categories={sorted(categories)}',flush=True)
except Exception as exc:
    print(f'CATEGORY TAG REAL DISCOVERY UNAVAILABLE: {type(exc).__name__}: {exc}',flush=True)
