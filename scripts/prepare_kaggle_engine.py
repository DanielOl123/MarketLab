import json
from pathlib import Path
root=Path("/tmp/marketlab-engine")
root.mkdir(exist_ok=True)
code=Path(__file__).with_name("kaggle_bootstrap.py").read_text(encoding="utf-8")
(root/"engine.ipynb").write_text(json.dumps({"cells":[{"cell_type":"code","metadata":{},"execution_count":None,"outputs":[],"source":code.splitlines(True)}],"metadata":{"kernelspec":{"display_name":"Python 3","language":"python","name":"python3"}},"nbformat":4,"nbformat_minor":4}))
(root/"kernel-metadata.json").write_text(json.dumps({"id":"danya11434/marketlab-engine","title":"MarketLab Engine","code_file":"engine.ipynb","language":"python","kernel_type":"notebook","is_private":True,"enable_gpu":False,"enable_internet":True,"dataset_sources":["danya11434/secrets"],"competition_sources":[],"kernel_sources":[]}))
