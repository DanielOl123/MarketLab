"""Telegram transport. Credentials must be supplied through server environment."""
import hashlib
import os
import secrets
import time
from urllib.parse import urlparse
import requests

class TelegramDeliveryError(RuntimeError):
    pass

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
