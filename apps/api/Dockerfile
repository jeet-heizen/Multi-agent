FROM python:3.13-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends libatomic1 curl ca-certificates gnupg ffmpeg \
    && rm -rf /var/lib/apt/lists/*

# Install Node.js + npm (for agent-browser CLI)
RUN curl -fsSL https://deb.nodesource.com/setup_22.x | bash - \
    && apt-get update \
    && apt-get install -y --no-install-recommends nodejs \
    && rm -rf /var/lib/apt/lists/*

COPY apps/api/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

# Install agent-browser CLI for browser automation and download Chromium once.
RUN npm install -g agent-browser \
    && agent-browser install

COPY apps/api/app /app/app
COPY apps/api/prisma /app/prisma
COPY apps/api/skills-bundled /app/skills-bundled
COPY apps/api/scripts /app/scripts
COPY SYSTEM_CAPABILITIES.md /app/SYSTEM_CAPABILITIES.md

RUN chmod +x /app/scripts/start.sh && prisma generate --schema /app/prisma/schema.prisma

CMD ["/app/scripts/start.sh"]

