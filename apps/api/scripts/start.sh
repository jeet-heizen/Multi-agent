#!/usr/bin/env sh
set -eu

prisma db push --schema /app/prisma/schema.prisma >/dev/null 2>&1 || true

exec uvicorn app.main:app --host 0.0.0.0 --port 8000

