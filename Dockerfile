
FROM node:22-slim AS frontend-build

WORKDIR /app/frontend

COPY frontend/package*.json ./
RUN npm install

COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim

WORKDIR /app

COPY pyproject.toml README.md ./
COPY mori ./mori
COPY benchmark ./benchmark
COPY data ./data

COPY --from=frontend-build /app/frontend/dist ./frontend/dist

RUN pip install --no-cache-dir .

ENV PYTHONPATH=/app

CMD ["sh", "-c", "uvicorn mori.api:app --host 0.0.0.0 --port ${PORT:-10000}"]

