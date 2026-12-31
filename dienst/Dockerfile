# InvoiceDesk & Leistungsakten Portal – ein Image für Web-Portal & Hintergrundjob
FROM node:22-alpine AS web
WORKDIR /web
COPY frontend/package.json ./
RUN npm install --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PORT=8080
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd -r -u 10001 portal
COPY rules.yaml ./
COPY portal ./portal
COPY --from=web /web/dist ./frontend/dist
USER portal
EXPOSE 8080
CMD ["sh", "-c", "python -m uvicorn portal.web:app --host 0.0.0.0 --port ${PORT:-8080}"]
