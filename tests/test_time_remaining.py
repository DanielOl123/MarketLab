"""Time Remaining contract: Active lifespan, Live starts and configurable threshold."""
import json
from datetime import datetime,timezone
from app import poly_time_remaining,discovery_config,poly_discovery_contracts
NOW=datetime(2026,12,23,12,tzinfo=timezone.utc).timestamp()
def market(**kw):
    return {**{'id':'100','question':'Example','closed':False,'acceptingOrders':True,
            'createdAt':'2026-12-22T12:00:00Z','endDate':'2026-12-23T13:00:00Z',
            'clobTokenIds':['101','102'],'outcomes':['Yes','No'],
            'outcomePrices':['0.5','0.5']},**kw}
def cfg(n):
    return discovery_config(json.dumps({'filters':{'time_remaining':n},
            'sort':'time_remaining','direction':'asc'}),'polymarket')
def test_active_remaining():
    p=poly_time_remaining({},market(),NOW)
    assert p['mode']=='Active' and round(p['percent'],2)==4
    assert poly_time_remaining({},market(createdAt=None),NOW) is None
    assert poly_time_remaining({},market(endDate='2026-12-22T12:00:00Z'),NOW) is None
    assert poly_time_remaining({},market(acceptingOrders=False),NOW) is None
def test_live_remaining():
    m=market(live=True,gameStartTime='2026-12-23T11:00:00Z')
    p=poly_time_remaining({'tags':[{'slug':'soccer'}]},m,NOW)
    assert p['mode']=='Live' and p['percent']==50
    assert poly_time_remaining({'tags':[{'slug':'nhl'}]},m,NOW)['percent']==round(100*105/165,8)
    assert poly_time_remaining({'tags':[{'slug':'tennis'}]},m,NOW)['percent']==round(100*90/150,8)
    assert poly_time_remaining({'tags':[{'slug':'esports'}],'title':'BO3 Valorant'},m,NOW)['percent']==round(100*120/180,8)
    assert poly_time_remaining({'title':'Presidential debate'},m,NOW)['percent']==50
    assert poly_time_remaining({'tags':[{'slug':'soccer'}]},market(live=True,gameStartTime='2026-12-23T08:00:00Z',endDate='2026-12-22T00:00:00Z'),NOW)['mode']=='Live'
    assert poly_time_remaining({},m,NOW)['mode']=='Live'
    assert poly_time_remaining({'tags':[{'slug':'soccer'}]},market(live=True),NOW)['mode']=='Live'
def test_filter_and_sort():
    e={'id':'123','title':'Example','tags':[{'slug':'soccer'}],'markets':[market(),market(id='200',endDate='2026-12-24T13:00:00Z',clobTokenIds=['201','202'])]}
    found=poly_discovery_contracts(e,cfg(10),NOW)
    assert len(found)==1 and found[0]['market_id']=='100'
    assert found[0]['discovery_metrics']['time_remaining']==4
    assert len(poly_discovery_contracts(e,cfg(0),NOW))==0
    assert len(poly_discovery_contracts(e,cfg(100),NOW))==2
    assert cfg(10)['sort']=='time_remaining'
    try:cfg(101)
    except Exception as exc:assert exc.status_code==400
    else:raise AssertionError('Threshold above 100 allowed')


def test_remaining_hours():
    p=poly_time_remaining({},market(),NOW)
    assert p['hours']==1
    e={'id':'123','title':'Example','markets':[market()]}
    c=cfg(10)
    c['filters']['remaining_hours']=0.5
    assert not poly_discovery_contracts(e,c,NOW)
    c['filters']['remaining_hours']=1
    assert len(poly_discovery_contracts(e,c,NOW))==1
    assert discovery_config(json.dumps({'filters':{'remaining_hours':2}}),'polymarket')['filters']['remaining_hours']==2


def test_scheduled_match_uses_same_expected_end_as_live():
    e={'slug':'cbb-ohio-robms-2026-12-23'}
    m=market(gameStartTime='2026-12-23T13:00:00Z',endDate='2026-12-23T12:00:00Z')
    active=poly_time_remaining(e,m,NOW)
    assert active is None
    live=poly_time_remaining(e,{**m,'live':True},NOW+3600)
    assert live['mode']=='Live' and live['percent']==100
    assert live['expected_end']=='2026-12-23T15:10:00+00:00'
    assert poly_time_remaining(e,{**m,'ended':True},NOW) is None
    assert poly_time_remaining({},m,NOW) is None
    assert poly_time_remaining({'tags':[{'slug':'nba'}]},market(),NOW)['hours']==1


def test_discovery_live_game_start_and_original_end():
    c=discovery_config(json.dumps({'effective_end':True,'filters':{'end':1},'sort':'end','direction':'asc'}),'polymarket')
    def found(**kw):
        return poly_discovery_contracts({'id':'123','title':'Example','markets':[market(**kw)]},c,NOW,event_ranking=True)
    assert found()
    assert not found(gameStartTime='2026-12-23T11:00:00Z')
    assert not found(live=True,gameStartTime='2026-12-23T12:30:00Z')
    result=found(live=True,gameStartTime='2026-12-23T11:00:00Z')
    assert result and result[0]['discovery_metrics']['notification_status']=='Live'
    assert result[0]['discovery_metrics']['effective_end_time']==NOW+3600
