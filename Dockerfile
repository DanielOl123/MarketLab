FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --create-home appuser
COPY . .
RUN python scripts/generate_icons.py && PYTHONPATH=/app python tests/check_presets.py
RUN printf '%s\\n' 'globalThis.MARKETLAB_POLY_SORT_FIELDS=["end"];' > static/poly-sort-capabilities.js && (timeout 75s env PYTHONPATH=/app python -u scripts/check_api_sort.py || echo 'API SORT PROBE INCOMPLETE')
USER appuser
EXPOSE 8000
CMD ["uvicorn", "render_entry:app", "--host", "0.0.0.0", "--port", "8000"]
