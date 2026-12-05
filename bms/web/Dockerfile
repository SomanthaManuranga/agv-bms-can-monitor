# AGV BMS dashboard in Docker (variant B) - backend (bms_live.py) + web server in one container.
# Build from the bms folder (see docker-compose.yml):   docker compose -f web/docker-compose.yml up -d --build
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1

# The only libraries the existing backend needs
RUN pip install --no-cache-dir python-can cantools

WORKDIR /bms
COPY bms_live.py bms.dbc ./
COPY web ./web

USER 1000:1000
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/api/health', timeout=4)" || exit 1

CMD ["python", "web/server.py", "--port", "8080"]
