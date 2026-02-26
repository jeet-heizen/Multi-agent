FROM python:3.13-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends libatomic1 \
    && rm -rf /var/lib/apt/lists/*

COPY apps/api/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY apps/api/app /app/app
COPY apps/api/prisma /app/prisma
COPY apps/api/skills-bundled /app/skills-bundled
COPY apps/api/scripts /app/scripts

RUN chmod +x /app/scripts/start.sh && prisma generate --schema /app/prisma/schema.prisma

CMD ["/app/scripts/start.sh"]

