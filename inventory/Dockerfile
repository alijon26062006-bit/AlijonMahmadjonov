FROM node:22-slim AS web
WORKDIR /src/web
COPY web/package.json web/package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci --no-audit --no-fund --fetch-retries 6 --fetch-timeout 120000
COPY shared /src/shared
COPY web ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
RUN useradd -u 10001 -m sia && mkdir -p /srv/photos && chown sia:sia /srv/photos
WORKDIR /srv/inventory/server
COPY server/requirements.txt server/requirements.lock ./
RUN --mount=type=cache,target=/root/.cache/pip pip install --retries 10 --timeout 60 -r requirements.txt -c requirements.lock
COPY models /srv/inventory/models
COPY server ./
COPY --from=web /src/web/dist /srv/inventory/web/dist
USER sia
EXPOSE 8080
CMD ["uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8080", "--proxy-headers", "--forwarded-allow-ips", "*", "--ws-max-size", "65536", "--no-access-log"]
