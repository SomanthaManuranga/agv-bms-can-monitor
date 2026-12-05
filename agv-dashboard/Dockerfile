# AGV Monitor - backend + dashboard in one small image (works on Raspberry Pi arm64)
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    AGV_FRONTEND_DIR=/app/frontend

WORKDIR /app/backend
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/app ./app
COPY frontend /app/frontend
COPY sample-data /app/sample-data

# Run as a normal user, not as root (docker-compose sets the matching user id).
USER 1000:1000

EXPOSE 8080
# The health check uses the same port as the server (AGV_PORT).
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
  CMD python -c "import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.environ.get('AGV_PORT', '8080') + '/api/health', timeout=4)" || exit 1

CMD ["python", "-m", "app"]
