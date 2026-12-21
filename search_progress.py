import re
import math

def live_remaining(m):
    d=m.get('sports_initial') or {}
    if d.get('ended') is True: return 0
    score=str(d.get('score') or '')
    best=re.search(r'\bBO\s*([13579])\b',score,re.I)
    if best:
        fields=score.split('|')
        series=re.fullmatch(r'\s*(\d+)-(\d+)\s*',fields[-2]) if len(fields)>=3 else None
        if not series:return None
        a,b=map(int,series.groups());n=int(best[1]);wins=n//2+1
        return 100-math.floor(100*max(a,b)/wins+0.5) if max(a,b)<=wins and a+b<=n else None
    period=str(d.get('period') or '').strip().upper()
    elapsed=str(d.get('elapsed') or '').strip()
    league=str(d.get('leagueAbbreviation') or d.get('league') or (m.get('sports_slug') or '').split('-')[0]).lower()
    sport=str(m.get('sport_label') or m.get('category') or '').lower()
    college=league in ('ncaab','ncaamb','cbb','ncaaw','ncaawb','wcbb','ncaawbb','ncaam') or sport.startswith('ncaa')
    basketball=college or sport=='basketball' or league in ('nba','wnba','euroleague','eurocup','fiba')
    clock=re.fullmatch(r'(\d{1,3}):(\d{2})',elapsed)
    seconds=int(clock[1])*60+int(clock[2]) if clock and int(clock[2])<60 else None
    minute=re.fullmatch(r"(\d{1,3})['′]?",elapsed)
    p=None
    if not basketball and period in ('1H','2H','HT','HALFTIME'):
        t=seconds/60 if seconds is not None else int(minute[1]) if minute else None
        if period in ('HT','HALFTIME'):p=50
        elif t is not None and t<=90 and (period!='2H' or t>=45):p=100*(90-t)/90
    else:
        half=re.fullmatch(r'H([12])|([12])H',period)
        rules={'nba':(4,12),'wnba':(4,10),'nfl':(4,15),'nhl':(3,20),'euroleague':(4,10),'eurocup':(4,10),'fiba':(4,10)}
        rule=((2,20) if half else (4,10)) if college else rules.get(league) or ((2,20) if basketball and half else None)
        match=re.fullmatch(r'(?:Q|P|PERIOD\s*)([1-4])',period)
        index=int(half[1] or half[2]) if half and basketball else int(match[1]) if match else None
        if basketball and period=='HT':p=50
        if rule and index and seconds is not None and index<=rule[0] and seconds<=rule[1]*60:
            p=100*((rule[0]-index)*rule[1]*60+seconds)/(rule[0]*rule[1]*60)
    return None if p is None else 100-math.floor(max(0,min(100,100-p))+0.5)
