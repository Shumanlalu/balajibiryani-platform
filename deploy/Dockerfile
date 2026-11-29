FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY backend/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

COPY backend /app
COPY deploy/entrypoint.sh /app/entrypoint.sh
RUN chmod +x /app/entrypoint.sh && mkdir -p /app/data /app/uploads

ENV PORT=8000 \
    BALAJI_DATABASE_URL=sqlite:////data/balajibiryani.db \
    BALAJI_UPLOAD_DIR=/data/uploads

EXPOSE 8000
ENTRYPOINT ["./entrypoint.sh"]
