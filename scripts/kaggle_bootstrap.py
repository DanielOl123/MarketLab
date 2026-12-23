"""Universal Kaggle worker cell: run only a successful main CI revision."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

REPO = "DanielOl123/MarketLab"
CI_URL = f"https://api.github.com/repos/{REPO}/actions/workflows/render-build.yml/runs?branch=main&event=push&status=success&per_page=1"
PREFIX = "marketlab:kaggle:full:v1:"


def approved_sha(payload):
    runs = payload.get("workflow_runs", [])
    if not runs:
        raise RuntimeError("No successful main CI run")
    run = runs[0]
    sha = run.get("head_sha", "")
    if (run.get("head_branch"), run.get("event"), run.get("status"), run.get("conclusion")) != (
        "main", "push", "completed", "success"
    ) or not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise RuntimeError("Invalid CI approval")
    return sha


def latest_success():
    request = Request(CI_URL, headers={"Accept": "application/vnd.github+json", "User-Agent": "MarketLab-Kaggle"})
    with urlopen(request, timeout=30) as response:
        return approved_sha(json.load(response))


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


def checkout_approved(sha, folder):
    subprocess.run(["git", "clone", "--branch", "main", f"https://github.com/{REPO}.git", str(folder)], check=True)
    subprocess.run(["git", "-C", str(folder), "merge-base", "--is-ancestor", sha, "origin/main"], check=True)
    subprocess.run(["git", "-C", str(folder), "checkout", "--detach", sha], check=True)
    actual = subprocess.check_output(["git", "-C", str(folder), "rev-parse", "HEAD"], text=True).strip()
    if actual != sha:
        raise RuntimeError("Checkout does not match approved revision")


def launch():
    sha = latest_success()
    config = redis_url("/kaggle/input")
    with tempfile.TemporaryDirectory(prefix="marketlab-") as tmp:
        folder = Path(tmp) / "repo"
        checkout_approved(sha, folder)
        subprocess.run([sys.executable, "-m", "pip", "install", "-r", "requirements.txt"], cwd=folder, check=True)
        env = dict(os.environ, MARKETLAB_SHARED_REDIS=config, MARKETLAB_WORKER_REVISION=sha)
        print("Starting reviewed worker:", sha, flush=True)
        subprocess.run([sys.executable, "kaggle_search.py"], cwd=folder, env=env, check=True)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--heartbeat"]:
        print(read_heartbeat(sys.argv[2]))
    else:
        launch()
