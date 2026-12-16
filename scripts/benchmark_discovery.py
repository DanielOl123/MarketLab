"""One bounded read-only comparison; no order placement, no credentials."""
import time, json
from concurrent.futures import ThreadPoolExecutor
from app import discovery_config,discovery_windows,poly_market_discovery_page
def main():
    anchor=time.time()
    config=discovery_config(json.dumps({'filters':{'volume':5000,'spread':3},'sort':'end','direction':'asc'}),'polymarket')
    windows=discovery_windows(anchor,config)
    def page(window):
        items,cursor,scanned=poly_market_discovery_page(config,'',anchor,window,anchor)
        return scanned
    start=time.perf_counter()
    serial=[page(window) for window in windows]
    serial_time=time.perf_counter()-start
    start=time.perf_counter()
    with ThreadPoolExecutor(max_workers=4) as pool:
        parallel=list(pool.map(page,windows))
    parallel_time=time.perf_counter()-start
    print(f'LIVE DISCOVERY BENCHMARK: sequential={serial_time:.3f}s ({sum(serial)} contracts), parallel={parallel_time:.3f}s ({sum(parallel)} contracts), ratio={serial_time/parallel_time:.2f}x, parallel throughput={sum(parallel)/parallel_time:.1f} contracts/s; 4 pages per run')
if __name__=='__main__':
    try:main()
    except Exception as exc:print(f'LIVE DISCOVERY BENCHMARK UNAVAILABLE: {type(exc).__name__}: {exc}')
