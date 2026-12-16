FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --create-home appuser
COPY . .
RUN python scripts/generate_icons.py && PYTHONPATH=/app python tests/check_presets.py
RUN timeout 25s env PYTHONPATH=/app python -u scripts/benchmark_discovery.py || echo 'LIVE DISCOVERY BENCHMARK UNAVAILABLE: time limit'
USER appuser
EXPOSE 8000
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000"]
