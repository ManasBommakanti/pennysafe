# Build from the repo root:  docker build -f backend/Dockerfile .
FROM python:3.13-slim

WORKDIR /app/backend
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY database/schema.sql /app/database/schema.sql
COPY database/migrations/ /app/database/migrations/
COPY backend/ .
RUN chmod +x docker-entrypoint.sh

ENV HOST=0.0.0.0 FINANCE_IN_DOCKER=1
EXPOSE 5000
ENTRYPOINT ["./docker-entrypoint.sh"]
