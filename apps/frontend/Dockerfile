FROM node:20-alpine

WORKDIR /app

ENV NODE_ENV=production

COPY package.json pnpm-workspace.yaml pnpm-lock.yaml tsconfig.base.json /app/
COPY apps/web /app/apps/web
COPY packages/api-client /app/packages/api-client

RUN corepack enable && pnpm install --no-frozen-lockfile

RUN pnpm --filter web build

EXPOSE 3000

CMD ["pnpm", "--filter", "web", "start"]

