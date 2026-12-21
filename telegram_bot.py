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
    tz=ZoneInfo('Europe/Berlin')
    def num(v):
        return f'{v:,.2f}'.rstrip('0').rstrip('.') if isinstance(v,(int,float)) else '—'
    def money(v):
        if not isinstance(v,(int,float)):return '—'
        for n,s in ((1e9,'B'),(1e6,'M'),(1e3,'K')):
            if abs(v)>=n:return '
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
    if signal.get('contracts'):
        key += ':event'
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
            json={'chat_id': chat, 'text': message,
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
+f'{v/n:.1f}'.rstrip('0').rstrip('.')+s
        return '
    now = time.time() if now is None else now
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
    digest = hashlib.sha256(f"{chat}:{signal['position_id']}".encode()).hexdigest()
    key = 'marketlab:automation:delivery:' + digest
    claim = 'pending:' + secrets.token_hex(16)
    # Keep uncertain deliveries claimed until after event end to avoid duplicate messages.
    ttl = max(86400, int(signal['end_at'] - now) + 86400)
    if not dedup:
        key += ':' + secrets.token_hex(16)
    if not db.set(key, claim, nx=True, ex=ttl):
        return 'duplicate_or_pending'
    try:
        response = post(f'https://api.telegram.org/bot{token}/sendMessage',
            json={'chat_id': chat, 'text': format_signal(signal, now),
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
+num(v)
    def end_label(v):
        try:
            d=datetime.fromisoformat(v.replace('Z','+00:00')).astimezone(tz)
            return d.strftime('%H:%M' if d.date()==datetime.fromtimestamp(now,tz).date() else '%d.%m %H:%M')
        except (ValueError,TypeError,AttributeError):return '—'
    lines=[signal['event_label']]
    for c in signal['contracts']:
        m=c['discovery_metrics'];p=c['positions'];prices=[x['price']*100 for x in p if isinstance(x.get('price'),(int,float))]
        price=(num(min(prices))+('–'+num(max(prices)) if min(prices)!=max(prices) else '')+'%') if prices else '—'
        values={'volume':'Vol: '+money(m.get('volume24h')),'end':end_label(m.get('end_date')),'price':'Price: '+price,'spread':'Spread: '+num(m.get('spread_cents'))+'¢','liquidity':'Liquidity: '+money(m.get('liquidity')),'change':'Change 24h: '+num(m.get('change'))+' pp'}
        lines.extend(['',c['question']])
        status=m.get('priority_label')
        if status:
            parts=[status]
            if status=='Live':
                d=m.get('sports_initial') or {};elapsed=str(d.get('elapsed') or '');period=str(d.get('period') or '')
                if d.get('score') is not None:parts.append(str(d['score']))
                minute=elapsed.rstrip("'′")
                if period.upper() in ('HT','HALFTIME'):parts.append('HT (50%)')
                elif period.upper() in ('1H','2H') and minute.isdigit() and int(minute)<=90:parts.append(f'{minute}′ ({int(int(minute)*100/90+0.5)}%)')
                elif elapsed or period:parts.append(' '.join(x for x in (period,elapsed) if x))
            lines.append(' · '.join(parts))
        lines.append(' · '.join([m.get('sport_label') or m.get('category') or 'Unknown']+[values[k] for k in ('volume','end','price','spread','liquidity','change') if k in signal['filters']]))
        url=next((x.get('market_url') for x in p if x.get('market_url')),None)
        if url and urlparse(url).scheme=='https' and urlparse(url).hostname in ('polymarket.com','www.polymarket.com'):lines.append(url)
        lines.extend(str(x.get('outcome') or 'Unknown')+' · '+(num(x['price']*100)+'%' if isinstance(x.get('price'),(int,float)) else '—') for x in p)
    return '\n'.join(lines)

def format_signal(signal, now=None):
    now = time.time() if now is None else now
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
    digest = hashlib.sha256(f"{chat}:{signal['position_id']}".encode()).hexdigest()
    key = 'marketlab:automation:delivery:' + digest
    claim = 'pending:' + secrets.token_hex(16)
    # Keep uncertain deliveries claimed until after event end to avoid duplicate messages.
    ttl = max(86400, int(signal['end_at'] - now) + 86400)
    if not dedup:
        key += ':' + secrets.token_hex(16)
    if not db.set(key, claim, nx=True, ex=ttl):
        return 'duplicate_or_pending'
    try:
        response = post(f'https://api.telegram.org/bot{token}/sendMessage',
            json={'chat_id': chat, 'text': format_signal(signal, now),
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
