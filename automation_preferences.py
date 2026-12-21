import json

KEY = 'marketlab:automation:preferences'
DEFAULTS = {'interval_minutes':30,'remaining_percent':10,'sync':'auto','delay':True,'dedup':True}
FILTER_KEY = 'marketlab:automation:filters'

def preferences(db):
    raw = db.get(KEY)
    result=DEFAULTS | (json.loads(raw) if raw else {})
    if result['sync']=='independent': result['sync']='manual'
    result.update(delay=True,dedup=True)
    return result

def validate(data):
    result = {k:data.get(k,v) for k,v in DEFAULTS.items()}
    if type(result['interval_minutes']) is not int or result['interval_minutes'] not in (5,10,15,30,60):
        raise ValueError('Invalid interval')
    if type(result['remaining_percent']) is not int or not 1 <= result['remaining_percent'] <= 100:
        raise ValueError('Invalid percentage')
    if result['sync'] not in ('auto','manual'):
        raise ValueError('Invalid sync mode')
    if any(type(result[k]) is not bool for k in ('delay','dedup')):
        raise ValueError('Invalid switch')
    result.update(delay=True,dedup=True)
    return result

def current_filters(db):
    return db.hget('marketlab:ui:v1','ml4-discovery-v2-polymarket') or db.hget('marketlab:ui:v1','ml4-discovery-v1-polymarket')
