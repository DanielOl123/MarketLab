"""Telegram transport. Credentials must be supplied through server environment."""
import hashlib
import os
import secrets
import time
from urllib.parse import urlparse
import requests

class TelegramDeliveryError(RuntimeError):
    pass

def format_event(signal, now):
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from html import escape
    from search_progress import live_remaining
    from app import discovery_time
    tz=ZoneInfo('Europe/Berlin')
    def num(v,d=2):
        return f'{v:,.{d}f}'.rstrip('0').rstrip('.') if isinstance(v,(int,float)) else '—'
    def money(v):
        if not isinstance(v,(int,float)):return '—'
        for n,s in ((1e9,'B'),(1e6,'M'),(1e3,'K')):
            if abs(v)>=n:return chr(36)+num(v/n,1)+s
        return chr(36)+num(v)
    def end_label(v):
        try:
            if len(v)==10:return datetime.fromisoformat(v).strftime('%d.%m')
            d=datetime.fromisoformat(v.replace('Z','+00:00')).astimezone(tz)
            today=datetime.fromtimestamp(now,tz)
            return d.strftime('%H:%M' if d.date()==today.date() else '%d.%m %H:%M' if d.year==today.year else '%d.%m.%Y %H:%M')
        except (ValueError,TypeError,AttributeError):return '—'
    def meta(m,p):
        prices=[x['price']*100 for x in p if isinstance(x.get('price'),(int,float))]
        price=(num(min(prices))+('–'+num(max(prices)) if min(prices)!=max(prices) else '')+'%') if prices else '—'
        values={'volume':'Vol: '+money(m.get('volume24h')),'end':end_label(m.get('end_date')),'price':'Price: '+price,'spread':'Spread: '+(num(m['spread_cents'],4)+'¢' if isinstance(m.get('spread_cents'),(int,float)) else '—'),'liquidity':'Liquidity: '+money(m.get('liquidity')),'change':'Change 24h: '+(num(m['change'])+' pp' if isinstance(m.get('change'),(int,float)) else '—')}
        status=m.get('priority_label') or m.get('notification_status') or ''
        parts=[status]
        if status=='Live':
            d=m.get('sports_initial') or {};elapsed=str(d.get('elapsed') or '');period=str(d.get('period') or '').upper()
            remaining=live_remaining(m)
            pct='—' if remaining is None else str(100-remaining)+'%'
            if d.get('score') is not None:parts.append(str(d['score']))
            minute=elapsed.rstrip("'′")
            clock='HT' if period in ('HT','HALFTIME') else minute+'′' if period in ('1H','2H') and minute.isdigit() else ' '.join(x for x in (period,elapsed) if x)
            parts.append(clock+' ('+pct+')' if clock else pct)
            if d.get('ended') is True:parts.append('Ended')
        else:
            start,end=discovery_time(m.get('start_date')),discovery_time(m.get('end_date'))
            if end is None:parts.append('Remaining: —')
            elif status in ('Awaiting Resolution','Overdue') or now>=end:
                parts.append('(100%)')
                late=max(0,int(now-end))
                if late:parts.append('+'+(f'{late//86400}d {late%86400//3600}h' if late>=86400 else f'{late//3600}h {late%3600//60}m' if late>=3600 else f'{late//60}m'))
            elif start is None or start>=end:parts.append('Remaining: —')
            else:parts.append('('+str(int(max(0,min(100,100*(now-start)/(end-start)))+0.5))+'%)')
        return [escape(' · '.join(filter(None,parts))),escape(' · '.join([m.get('sport_label') or m.get('category') or 'Unknown']+[values[k] for k in ('volume','end','price','spread','liquidity','change') if k in signal['filters']]))]
    def link(positions):
        for p in positions:
            url=p.get('market_url') or ''
            if urlparse(url).scheme=='https' and urlparse(url).hostname in ('polymarket.com','www.polymarket.com'):
                return '<a href="'+escape(url,quote=True)+'">Polymarket ↗</a>'
        return ''
    contracts=signal['contracts']
    representative=next((c for c in contracts if c['market_id']==signal.get('matching_contract')),contracts[0])
    lines=['<b>'+escape(signal['event_label'])+'</b>',*meta(signal.get('event_metrics') or representative['discovery_metrics'],representative['positions'])]
    url=link(representative['positions']) or link([p for c in contracts for p in c['positions']])
    if url:lines.append(url)
    for c in contracts:
        p=c['positions']
        lines.extend(['','<b>'+escape(c['question'])+'</b>',*meta(c['discovery_metrics'],p)])
        lines.extend(escape(str(x.get('outcome') or 'Unknown')+' '+(num(x['price']*100)+'%' if isinstance(x.get('price'),(int,float)) else '—')) for x in p)
        url=link(p)
        if url:lines.append(url)
    return '\n'.join(lines)

def format_signal(signal, now=None):
    now = time.time() if now is None else now
    if signal.get('contracts'):
        return format_event(signal,now)
    remaining = max(0, int(signal['end_at'] - now))
    price = signal.get('price')
    price_text = f'{price * 100:.2f}%' if isinstance(price, (int, float)) else 'Unavailable'
    text = (f"Market Lab — New Signal\n\n{str(signal['question'])[:2000]}\n"
            f"Outcome: {str(signal.get('outcome') or 'Unknown')[:200]}\n"
            f"Price: {price_text}\nTime remaining: {remaining // 60}m {remaining % 60}s")
    url = signal.get('url') or ''
    parsed = urlparse(url)
    if parsed.scheme == 'https' and parsed.hostname in ('polymarket.com', 'www.polymarket.com') and len(url) <= 1000:
        text += '\n\n' + url
    return text

def send_signal(db, signal, *, now=None, post=requests.post, dedup=True):
    now = time.time() if now is None else now
    if not signal['due_at'] <= now < signal['end_at']:
        return 'outside_window'
    token = (os.environ.get('MARKETLAB_TELEGRAM_BOT_TOKEN') or os.environ.get('TELEGRAM_BOT_TOK'))
    chat = (os.environ.get('MARKETLAB_TELEGRAM_CHAT_ID') or os.environ.get('TELEGRAM_CHAT_ID'))
    if not token or not chat:
        raise TelegramDeliveryError('Telegram credentials are not configured')
    digest = hashlib.sha256(f"{chat}:{signal.get('event_id') if signal.get('contracts') else signal['position_id']}".encode()).hexdigest()
    key = 'marketlab:automation:delivery:' + digest
    message = format_signal(signal, now)
    if len(message.encode('utf-16-le'))//2 > 4096:
        raise TelegramDeliveryError('Event snapshot exceeds Telegram message limit')
    claim = 'pending:' + secrets.token_hex(16)
    # Keep uncertain deliveries claimed until after event end to avoid duplicate messages.
    ttl = max(86400, int(signal['end_at'] - now) + 86400)
    if not dedup:
        key += ':' + secrets.token_hex(16)
    if not db.set(key, claim, nx=True, ex=ttl):
        return 'duplicate_or_pending'
    try:
        response = post(f'https://api.telegram.org/bot{token}/sendMessage',
            json={'chat_id': chat, 'text': message, **({'parse_mode':'HTML'} if signal.get('contracts') else {}),
                  'link_preview_options': {'is_disabled': True}}, timeout=(5, 15))
        payload = response.json()
    except (requests.RequestException, ValueError):
        # Do not expose the token in exception URLs; delivery may have succeeded.
        raise TelegramDeliveryError('Telegram delivery uncertain; claim retained') from None
    if response.ok and payload.get('ok') is True:
        db.set(key, 'sent', ex=ttl)
        return 'sent'
    if payload.get('ok') is False and 400 <= response.status_code < 500:
        db.eval("if redis.call('GET',KEYS[1])==ARGV[1] then return redis.call('DEL',KEYS[1]) else return 0 end", 1, key, claim)
        raise TelegramDeliveryError(f'Telegram rejected delivery (HTTP {response.status_code})')
    raise TelegramDeliveryError('Telegram delivery uncertain; claim retained')
