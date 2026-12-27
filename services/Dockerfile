# One Dockerfile, six independent images: docker build --build-arg SERVICE=machine services/
FROM python:3.12-slim
ARG SERVICE
ARG APP_VERSION=dev
ENV PYTHONUNBUFFERED=1 SERVICE_NAME=${SERVICE} DB_PATH=/data/${SERVICE}.db APP_VERSION=${APP_VERSION}
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY common ./common
COPY ${SERVICE}/app.py .
RUN useradd --system --uid 10001 app && mkdir /data && chown app /data
USER app
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --retries=5 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:' + __import__('os').getenv('PORT', '8000') + '/health', timeout=2)"
CMD ["sh", "-c", "exec uvicorn app:app --host 0.0.0.0 --port ${PORT:-8000}"]
