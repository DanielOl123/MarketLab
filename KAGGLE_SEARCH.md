# Kaggle Search pilot

Only Polymarket discovery pages move to Kaggle. Render retains chart data,
indicators, Kraken, UI and existing authentication. Automation remains disabled.

1. Create a private Kaggle notebook with internet enabled, CPU only.
2. Add a Kaggle secret named MARKETLAB_SHARED_REDIS containing the existing
   MarketLab Redis connection URL. Never put it in source or notebook output.
3. In the notebook run the following, replacing APPROVED_SHA with the reviewed
   commit SHA:
```python
import os, subprocess, sys
from kaggle_secrets import UserSecretsClient
os.environ["MARKETLAB_SHARED_REDIS"] = UserSecretsClient().get_secret("MARKETLAB_SHARED_REDIS")
subprocess.run(["git","clone","https://github.com/DanielOl123/MarketLab.git","/tmp/marketlab"],check=True)
os.chdir("/tmp/marketlab")
subprocess.run(["git","checkout","APPROVED_SHA"],check=True)
subprocess.run([sys.executable,"-m","pip","install","-r","requirements.txt"],check=True)
subprocess.run([sys.executable,"kaggle_search.py"],check=True)
```
4. Test with a separate Redis instance before production. Verify page parity,
   timeouts, worker exclusivity, queue expiry, Redis usage and response size.
5. Only after a successful worker test, set MARKETLAB_SEARCH_ENGINE=kaggle
   on Render. Unset it to restore local search. No automatic fallback.
6. GitHub restart controller is a separate follow-up after the pilot, using
   approved revision and a verified Kaggle identity. Do not reuse Buy-Sell
   notebook or credentials dataset without explicit configuration.

Pilot uses existing browser pagination; closing the browser does not complete
the whole search. Persistent full-search jobs and future automation are later work.
