FROM node:24-bookworm-slim AS frontend
WORKDIR /build/frontend
ENV NEXT_TELEMETRY_DISABLED=1 NEXT_PUBLIC_API_BASE=/api NEXT_PUBLIC_DEPLOYMENT_TARGET=container LEXFLOW_BACKEND_PROXY=http://127.0.0.1:8000
RUN npm install --global pnpm@11.22.0
COPY frontend/package.json frontend/pnpm-lock.yaml frontend/pnpm-workspace.yaml ./
RUN pnpm install --frozen-lockfile --ignore-scripts
COPY frontend/ ./
RUN pnpm build

FROM python:3.12-slim-bookworm AS python
RUN python -m venv /opt/venv
COPY backend/requirements-cloud.txt /tmp/requirements-cloud.txt
RUN /opt/venv/bin/pip install --no-cache-dir -r /tmp/requirements-cloud.txt

FROM python:3.12-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg libgomp1 libgl1 libglib2.0-0 bash ca-certificates && rm -rf /var/lib/apt/lists/*
COPY --from=frontend /usr/local/bin/node /usr/local/bin/node
COPY --from=python /opt/venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 NEXT_TELEMETRY_DISABLED=1 NODE_ENV=production HOSTNAME=0.0.0.0 PORT=3000
WORKDIR /app
COPY backend/app /app/backend/app
COPY backend/alembic /app/backend/alembic
COPY backend/alembic.ini /app/backend/alembic.ini
COPY backend/models /app/backend/models
COPY scripts/verify-local-models.py /app/scripts/verify-local-models.py
COPY deploy/entrypoint.sh /app/deploy/entrypoint.sh
COPY --from=frontend /build/frontend/.next/standalone /app/frontend
COPY --from=frontend /build/frontend/.next/static /app/frontend/.next/static
COPY --from=frontend /build/frontend/public /app/frontend/public
RUN groupadd --gid 10001 lexflow && useradd --uid 10001 --gid 10001 --no-create-home lexflow && mkdir -p /data/uploads && chown -R 10001:10001 /data && chmod +x /app/deploy/entrypoint.sh
USER 10001:10001
EXPOSE 3000
ENTRYPOINT ["bash", "/app/deploy/entrypoint.sh"]
