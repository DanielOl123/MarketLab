import json, os, re
from pathlib import Path
sha=os.environ["APPROVED_SHA"]
assert re.fullmatch(r"[0-9a-f]{40}",sha)
root=Path("/tmp/marketlab-engine")
root.mkdir(exist_ok=True)
code=f"""import os, subprocess, sys
import json, pathlib
from urllib.parse import urlsplit
root = pathlib.Path('/kaggle/input')
values = set()
formats = set()
for p in root.rglob('*'):
    if not p.is_file() or p.stat().st_size > 65536:
        continue
    if 'secrets' not in [part.lower() for part in p.parts]:
        continue
    try:
        raw = p.read_text(encoding='utf-8-sig')
        try:
            obj = json.loads(raw)
        except ValueError:
            obj = None
        candidates = []
        if isinstance(obj, dict):
            candidates.append(obj.get('MARKETLAB_SHARED_REDIS'))
            formats.add('JSON')
        for line in raw.splitlines():
            key, sep, val = line.strip().removeprefix('export ').partition('=')
            if sep and key.strip() == 'MARKETLAB_SHARED_REDIS':
                candidates.append(val.strip().strip(chr(34)+chr(39)))
                formats.add('ENV')
        if p.stem.upper() == 'MARKETLAB_SHARED_REDIS':
            candidates.append(raw.strip())
            formats.add('TXT')
        for val in candidates:
            if isinstance(val, str) and urlsplit(val).scheme in ('redis', 'rediss') and urlsplit(val).hostname:
                values.add(val)
    except Exception:
        continue
print('Secrets formats detected:', ','.join(sorted(formats)), flush=True)
if len(values) != 1:
    raise RuntimeError('Redis configuration missing or ambiguous')
os.environ['MARKETLAB_SHARED_REDIS'] = values.pop()
print('Redis configuration loaded from private dataset', flush=True)
subprocess.run(['git','clone','https://github.com/DanielOl123/MarketLab.git','/tmp/marketlab'],check=True)
os.chdir('/tmp/marketlab')
subprocess.run(['git','checkout','{sha}'],check=True)
os.environ['MARKETLAB_WORKER_REVISION'] = '{sha}'
subprocess.run([sys.executable,'-m','pip','install','-r','requirements.txt'],check=True)
subprocess.run([sys.executable,'kaggle_search.py'],check=True)
"""
(root/"engine.ipynb").write_text(json.dumps({"cells":[{"cell_type":"code","metadata":{},"execution_count":None,"outputs":[],"source":code.splitlines(True)}],"metadata":{"kernelspec":{"display_name":"Python 3","language":"python","name":"python3"}},"nbformat":4,"nbformat_minor":4}))
(root/"kernel-metadata.json").write_text(json.dumps({"id":"danya11434/marketlab-engine","title":"MarketLab Engine","code_file":"engine.ipynb","language":"python","kernel_type":"notebook","is_private":True,"enable_gpu":False,"enable_internet":True,"dataset_sources":["danya11434/secrets"],"competition_sources":[],"kernel_sources":[]}))
