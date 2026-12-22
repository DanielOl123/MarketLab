import json, os, re
from pathlib import Path
sha=os.environ["APPROVED_SHA"]
assert re.fullmatch(r"[0-9a-f]{40}",sha)
root=Path("/tmp/marketlab-engine")
root.mkdir(exist_ok=True)
code=f"""import os, subprocess, sys
from kaggle_secrets import UserSecretsClient
os.environ['MARKETLAB_SHARED_REDIS']=UserSecretsClient().get_secret('MARKETLAB_SHARED_REDIS')
subprocess.run(['git','clone','https://github.com/DanielOl123/MarketLab.git','/tmp/marketlab'],check=True)
os.chdir('/tmp/marketlab')
subprocess.run(['git','checkout','{sha}'],check=True)
subprocess.run([sys.executable,'-m','pip','install','-r','requirements.txt'],check=True)
subprocess.run([sys.executable,'kaggle_search.py'],check=True)
"""
(root/"engine.ipynb").write_text(json.dumps({"cells":[{"cell_type":"code","metadata":{},"execution_count":None,"outputs":[],"source":code.splitlines(True)}],"metadata":{"kernelspec":{"display_name":"Python 3","language":"python","name":"python3"}},"nbformat":4,"nbformat_minor":4}))
(root/"kernel-metadata.json").write_text(json.dumps({"id":"danya11434/marketlab-engine","title":"MarketLab Engine","code_file":"engine.ipynb","language":"python","kernel_type":"notebook","is_private":True,"enable_gpu":False,"enable_internet":True,"dataset_sources":["danya11434/secrets"],"competition_sources":[],"kernel_sources":[]}))
