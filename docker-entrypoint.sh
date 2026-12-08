#!/bin/sh
# Kalici disk root sahipliginde baglanabilir (Railway, Fly): sahipligi duzelt, sonra yetkisiz kullaniciya gec.
set -e
mkdir -p "${DATA_DIR:-/data}"
if [ "$(id -u)" = "0" ]; then
  chown -R app:app "${DATA_DIR:-/data}"
  exec setpriv --reuid=app --regid=app --init-groups python serve.py
fi
exec python serve.py
