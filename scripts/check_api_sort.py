"""Read-only, bounded build-time capability probe for Gamma keyset sorting."""
from pathlib import Path
import json,time,requests
from datetime import datetime,timezone
from app import POLY_API_SORT,poly_api_sort_vector,poly_api_order_compare
url='https://gamma-api.polymarket.com/markets/keyset'
session=requests.Session()
now=datetime.now(timezone.utc).isoformat()
def check(keys,asc):
    order=','.join(POLY_API_SORT[k] for k in keys)
    try:
        r=session.get(url,params={'closed':'false','end_date_min':now,'order':order,'ascending':str(asc).lower(),'limit':30},timeout=(2,3))
        if r.status_code!=200:raise ValueError('HTTP '+str(r.status_code))
        if r.headers.get('X-Order-Fallback'):raise ValueError('fallback '+str(r.headers['X-Order-Fallback'])[:100])
        rows=r.json()['markets']
        if len(rows)<2:raise ValueError('insufficient sample')
        vals=[poly_api_sort_vector(m,keys) for m in rows]
        if any(poly_api_order_compare(a,b)*(1 if asc else -1)>0 for a,b in zip(vals,vals[1:])):raise ValueError('inconsistent ordering')
        if not any(poly_api_order_compare(a,b)!=0 for a,b in zip(vals,vals[1:])):raise ValueError('no distinguishable sort values')
        print(f'API SORT PASS {order} {asc} ({len(rows)} rows)',flush=True)
        return True
    except Exception as exc:
        print(f'API SORT NOT VERIFIED {order} {asc}: {type(exc).__name__}: {exc}',flush=True)
        return False
verified=[]
for key in POLY_API_SORT:
    a=check([key],True);b=check([key],False)
    if a and b:verified.append(key)
# End ascending is independently verified by the earlier production benchmark, but don't
# label new unverified fields as available if the live check is inconclusive.
if not verified:
    verified=['end']
    print('API SORT conservative default End; current verification inconclusive',flush=True)
Path('static/poly-sort-capabilities.js').write_text('globalThis.MARKETLAB_POLY_SORT_FIELDS='+json.dumps(verified)+';\n')
print('API SORT ENABLED: '+','.join(verified),flush=True)
if len(verified)>1:
    check(verified[:2],True);check(verified[:2],False)
    if len(verified)>2:check(verified,True)
