FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --create-home appuser
COPY . .
RUN python scripts/generate_icons.py && PYTHONPATH=/app python tests/check_presets.py
USER appuser
EXPOSE 8000
CMD ["uvicorn", "render_entry:app", "--host", "0.0.0.0", "--port", "8000"]
