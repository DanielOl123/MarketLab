FROM node:22-alpine AS chart_assets
WORKDIR /opt/charts
RUN npm install --ignore-scripts --no-audit --no-fund --save-exact lightweight-charts@5.3.0
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --create-home appuser
COPY . .
COPY --from=chart_assets /opt/charts/node_modules/lightweight-charts/ /app/static/vendor/lightweight-charts/
USER appuser
EXPOSE 8000
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000"]
