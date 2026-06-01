#!/usr/bin/env sh
set -e

echo "Applying database migrations..."
/app/.uv_env/bin/python -m alembic upgrade head

echo "Starting bot..."
exec "$@"