# Reachsmith web arayuzu - ortak sunucu imaji. Ayrintilar: DEPLOY.md
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HOST=0.0.0.0 \
    PORT=8000 \
    DATA_DIR=/data \
    PROFILES_DIR=/data/profiles

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .
RUN useradd --create-home --uid 10001 app \
    && mkdir -p /data \
    && chown -R app:app /data \
    && chmod +x docker-entrypoint.sh

# Kalici disk /data yoluna baglanir (Railway volume ya da docker -v): veritabani, ciktilar, exclude.csv, profiller
EXPOSE 8000
HEALTHCHECK --interval=60s --timeout=5s CMD python -c "import os,urllib.request;urllib.request.urlopen('http://127.0.0.1:'+os.environ.get('PORT','8000')+'/saglik')"
ENTRYPOINT ["./docker-entrypoint.sh"]
