#!/bin/sh
# Writes /app/apps/web/public/env.js at container startup.
# Next.js serves the public/ folder at /, so the browser loads /env.js
# before any app code, making NEXT_PUBLIC_* values truly runtime-injectable.
set -e

OUT="/app/apps/web/public/env.js"

cat > "$OUT" <<EOF
window.__env = {
  NEXT_PUBLIC_API_URL: "${NEXT_PUBLIC_API_URL:-http://localhost:8000}",
  NEXT_PUBLIC_VOIP_API_URL: "${NEXT_PUBLIC_VOIP_API_URL:-http://localhost:5000}",
  NEXT_PUBLIC_NANGO_API_BASE_URL: "${NEXT_PUBLIC_NANGO_API_BASE_URL:-}",
  NEXT_PUBLIC_NANGO_CONNECT_BASE_URL: "${NEXT_PUBLIC_NANGO_CONNECT_BASE_URL:-}",
};
EOF

echo "Runtime env written to $OUT"
