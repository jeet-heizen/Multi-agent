#!/usr/bin/env bash
# deploy.sh — pull latest ECR images and restart services
#
# Prerequisites on the VM (one-time setup):
#   1. AWS credentials via `aws configure` or:
#        export AWS_ACCESS_KEY_ID=...
#        export AWS_SECRET_ACCESS_KEY=...
#   2. .env files placed at:
#        <repo-root>/apps/api/.env
#        <repo-root>/apps/web/.env.local
#
# Note: NEXT_PUBLIC_* vars are baked into the web image at CI build time
# via GitHub Actions Variables — not from .env.local at runtime.
# To change them, update the GitHub Variables and re-run the workflow.
#
# Usage:
#   ./deploy.sh          # pulls :latest
#   ./deploy.sh abc1234  # pulls a specific tag
set -euo pipefail

ECR_REGISTRY="575108922291.dkr.ecr.ap-south-1.amazonaws.com"
AWS_REGION="ap-south-1"
IMAGE_TAG="${1:-latest}"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

COMPOSE="docker compose -f $SCRIPT_DIR/docker-compose.yml"

# ── Sanity checks ─────────────────────────────────────────────────────────────
if [ ! -f "$REPO_ROOT/apps/api/.env" ]; then
  echo "ERROR: $REPO_ROOT/apps/api/.env not found."
  echo "       Place your API env file there before running deploy."
  exit 1
fi

if [ ! -f "$REPO_ROOT/apps/web/.env.local" ]; then
  echo "ERROR: $REPO_ROOT/apps/web/.env.local not found."
  echo "       Place your web env file there before running deploy."
  exit 1
fi

# ── ECR login ─────────────────────────────────────────────────────────────────
echo "==> Logging in to ECR ($ECR_REGISTRY)..."
aws ecr get-login-password --region "$AWS_REGION" \
  | docker login --username AWS --password-stdin "$ECR_REGISTRY"

export ECR_REGISTRY
export IMAGE_TAG

# ── Pull images from ECR ──────────────────────────────────────────────────────
echo "==> Pulling images from ECR (tag: $IMAGE_TAG)..."
$COMPOSE pull api web

# ── Start all services ────────────────────────────────────────────────────────
echo "==> Starting services..."
$COMPOSE up -d --remove-orphans

echo "==> Cleaning up dangling images..."
docker image prune -f

echo ""
echo "Deploy complete. Running containers:"
$COMPOSE ps
