"""Universal Kaggle worker cell: run the current main revision."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit

REPO = "DanielOl123/MarketLab"
PREFIX = "marketlab:kaggle:full:v1:"


def redis_url(root):
    values = set()
    for p in Path(root).rglob("*"):
        if "secrets" not in [part.lower() for part in p.parts]:
            continue
        try:
            if not p.is_file() or p.stat().st_size > 65536:
                continue
            raw = p.read_text(encoding="utf-8-sig")
            try:
                obj = json.loads(raw)
            except ValueError:
                obj = None
            candidates = [obj.get("MARKETLAB_SHARED_REDIS")] if isinstance(obj, dict) else []
            for line in raw.splitlines():
                key, sep, val = line.strip().removeprefix("export ").partition("=")
                if sep and key.strip() == "MARKETLAB_SHARED_REDIS":
                    candidates.append(val.strip().strip(chr(34) + chr(39)))
            if p.stem.upper() == "MARKETLAB_SHARED_REDIS":
                candidates.append(raw.strip())
            for val in candidates:
                if isinstance(val, str) and urlsplit(val).scheme in ("redis", "rediss") and urlsplit(val).hostname:
                    values.add(val)
        except (OSError, UnicodeError, ValueError):
            continue
    if len(values) != 1:
        raise RuntimeError("Redis configuration missing or ambiguous")
    return values.pop()


def heartbeat(db):
    ready, revision, lock, handover = db.mget([PREFIX + k for k in ("ready", "revision", "lock", "handover")])
    if handover or (lock and not ready):
        return "transition"
    if ready == "1" and lock and re.fullmatch(r"[0-9a-f]{40}", revision or ""):
        return revision
    if ready or lock:
        return "unknown"
    return "offline"


def read_heartbeat(root):
    import redis
    try:
        db = redis.Redis.from_url(redis_url(root), decode_responses=True, socket_connect_timeout=10, socket_timeout=10)
        return heartbeat(db)
    except Exception:
        raise RuntimeError("Unable to read Redis heartbeat") from None


def checkout_main(folder):
    subprocess.run(["git", "clone", "--branch", "main", "--single-branch", f"https://github.com/{REPO}.git", str(folder)], check=True)
    actual = subprocess.check_output(["git", "-C", str(folder), "rev-parse", "HEAD"], text=True).strip()
    if not re.fullmatch(r"[0-9a-f]{40}", actual):
        raise RuntimeError("Unable to determine main revision")
    subprocess.run(["git", "-C", str(folder), "checkout", "--detach", actual], check=True)
    return actual


def launch():
    config = redis_url("/kaggle/input")
    with tempfile.TemporaryDirectory(prefix="marketlab-") as tmp:
        folder = Path(tmp) / "repo"
        sha = checkout_main(folder)
        subprocess.run([sys.executable, "-m", "pip", "install", "-r", "requirements.txt"], cwd=folder, check=True)
        env = dict(os.environ, MARKETLAB_SHARED_REDIS=config, MARKETLAB_WORKER_REVISION=sha)
        print("Starting main worker:", sha, flush=True)
        subprocess.run([sys.executable, "kaggle_search.py"], cwd=folder, env=env, check=True)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--heartbeat"]:
        print(read_heartbeat(sys.argv[2]))
    else:
        launch()
