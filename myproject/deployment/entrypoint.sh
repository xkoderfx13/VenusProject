#!/bin/bash
set -e

# Activate venv created by Nixpacks (if present)
if [ -f /app/venv/bin/activate ]; then
    source /app/venv/bin/activate
fi

# Wait for database to be ready
echo "[entrypoint] Waiting for database..."
for i in $(seq 1 30); do
    python -c "
import os, sys
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'myproject.settings')
import django; django.setup()
from django.db import connection
connection.ensure_connection()
" 2>/dev/null && break
    echo "[entrypoint] DB not ready, retrying ($i/30)..."
    sleep 2
done

echo "[entrypoint] Running migrations..."
python manage.py migrate --run-syncdb --fake-initial

echo "[entrypoint] Collecting static files..."
python manage.py collectstatic --noinput --clear

echo "[entrypoint] Starting Gunicorn..."
exec gunicorn \
    --bind 0.0.0.0:${PORT:-8000} \
    --workers 1 \
    --timeout 300 \
    --access-logfile - \
    --error-logfile - \
    --log-level info \
    myproject.wsgi:application
