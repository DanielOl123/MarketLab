import base64
import hashlib
import hmac
import json
import os
import time
from fastapi import HTTPException

def decode(value):
    return base64.urlsafe_b64decode(value + '=' * (-len(value) % 4))

def verify_qstash(request, body):
    try:
        a, b, c = request.headers.get('upstash-signature', '').split('.')
        header, claims = json.loads(decode(a)), json.loads(decode(b))
        if header.get('alg') != 'HS256':
            raise ValueError()
        keys = [os.getenv('QSTASH_CURRENT_SIGNING_KEY'), os.getenv('QSTASH_NEXT_SIGNING_KEY')]
        if not any(k and hmac.compare_digest(hmac.digest(k.encode(), (a+'.'+b).encode(), 'sha256'), decode(c)) for k in keys):
            raise ValueError()
        now = time.time()
        destination = os.environ['MARKETLAB_AUTOMATION_URL'].rstrip('/') + request.url.path
        if claims.get('iss') != 'Upstash' or claims.get('sub') != destination:
            raise ValueError()
        if not claims['nbf'] <= now <= claims['exp']:
            raise ValueError()
        if not hmac.compare_digest(decode(claims['body']), hashlib.sha256(body).digest()):
            raise ValueError()
    except Exception:
        raise HTTPException(403, 'Invalid QStash signature') from None
