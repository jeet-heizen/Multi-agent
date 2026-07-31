FROM node:22-alpine

WORKDIR /app

ENV NODE_ENV=production

COPY package.json pnpm-workspace.yaml pnpm-lock.yaml tsconfig.base.json /app/
COPY apps/web /app/apps/web
COPY packages/api-client /app/packages/api-client

RUN corepack enable && pnpm install --no-frozen-lockfile

# Run Next.js build from package dir so path alias @/* resolves to ./src/*
WORKDIR /app/apps/web
RUN pnpm exec next build
WORKDIR /app

RUN chmod +x /app/apps/web/scripts/generate-runtime-env.sh

EXPOSE 3000

# Generate /public/env.js from runtime env vars, then start Next.js
CMD ["/bin/sh", "-c", "/app/apps/web/scripts/generate-runtime-env.sh && pnpm --filter web start"]

USER 65532:65532
HEALTHCHECK --interval=30s --timeout=3s CMD wget -q --spider http://localhost:3000/ || exit 1
