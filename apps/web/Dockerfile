FROM node:20-alpine

WORKDIR /app

ENV NODE_ENV=production

# NEXT_PUBLIC_* vars are inlined into the JS bundle by Next.js at build time.
# env_file at container runtime has no effect on them — they must be passed
# here as build args. Set these as GitHub Actions Variables and pass via
# build-args in the workflow (see .github/workflows/build-push-ecr.yml).
ARG NEXT_PUBLIC_API_URL=http://localhost:8000
ARG NEXT_PUBLIC_VOIP_API_URL=http://localhost:5000
ARG NEXT_PUBLIC_NANGO_API_BASE_URL=http://localhost:3003
ARG NEXT_PUBLIC_NANGO_CONNECT_BASE_URL=http://localhost:3003

ENV NEXT_PUBLIC_API_URL=$NEXT_PUBLIC_API_URL
ENV NEXT_PUBLIC_VOIP_API_URL=$NEXT_PUBLIC_VOIP_API_URL
ENV NEXT_PUBLIC_NANGO_API_BASE_URL=$NEXT_PUBLIC_NANGO_API_BASE_URL
ENV NEXT_PUBLIC_NANGO_CONNECT_BASE_URL=$NEXT_PUBLIC_NANGO_CONNECT_BASE_URL

COPY package.json pnpm-workspace.yaml pnpm-lock.yaml tsconfig.base.json /app/
COPY apps/web /app/apps/web
COPY packages/api-client /app/packages/api-client

RUN corepack enable && pnpm install --no-frozen-lockfile

# Run Next.js build from package dir so path alias @/* resolves to ./src/*
WORKDIR /app/apps/web
RUN pnpm exec next build
WORKDIR /app

EXPOSE 3000

CMD ["pnpm", "--filter", "web", "start"]
