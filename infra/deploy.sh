#!/usr/bin/env bash
# deploy.sh — deploy services using ECR (api) + local build (web)
#
# Why web is built locally:
#   Next.js bakes NEXT_PUBLIC_* vars at build time — env_file at runtime
#   has no effect on them. Building web locally ensures your .env.local
#   values are embedded correctly in the Next.js bundle.
#
# Prerequisites on the VM (one-time setup):
#   1. AWS credentials configured via `aws configure` or:
#        export AWS_ACCESS_KEY_ID=...
#        export AWS_SECRET_ACCESS_KEY=...
#        export AWS_DEFAULT_REGION=ap-south-1
#   2. .env files placed at:
#        <repo-root>/apps/api/.env
#        <repo-root>/apps/web/.env.local
#
# Usage:
#   ./deploy.sh          # api pulls :latest, web builds from local source
#   ./deploy.sh abc1234  # api pulls a specific tag
set -euo pipefail

ECR_REGISTRY="575108922291.dkr.ecr.ap-south-1.amazonaws.com"
AWS_REGION="ap-south-1"
IMAGE_TAG="${1:-latest}"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

COMPOSE="docker compose --project-directory $REPO_ROOT -f $SCRIPT_DIR/docker-compose.yml"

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

# ── Pull server (API) image from ECR ─────────────────────────────────────────
# API env vars are runtime-only, so pulling the pre-built ECR image is fine.
echo "==> Pulling server image from ECR (tag: $IMAGE_TAG)..."
$COMPOSE pull api

# ── Build web image locally ───────────────────────────────────────────────────
# NEXT_PUBLIC_* vars must be present at build time. Building locally ensures
# your apps/web/.env.local values are baked into the Next.js bundle.
echo "==> Building web image locally (bakes in .env.local)..."
$COMPOSE build web

# ── Start all services ────────────────────────────────────────────────────────
echo "==> Starting services..."
$COMPOSE up -d --remove-orphans

echo "==> Cleaning up dangling images..."
docker image prune -f

echo ""
echo "Deploy complete. Running containers:"
$COMPOSE ps
