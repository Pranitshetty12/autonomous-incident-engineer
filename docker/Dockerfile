# One pinned base for everything. Each target copies only what that process may read.
FROM python:3.13-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7 AS base
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1

FROM base AS shop
COPY docker/shop.txt /tmp/
RUN pip install -r /tmp/shop.txt
USER 10001:10001

FROM base AS platform
RUN apt-get update && apt-get install -y --no-install-recommends git
COPY docker/platform.txt /tmp/
RUN pip install -r /tmp/platform.txt
WORKDIR /app

# The lab is the only image with the scenario answers and a Docker client.
FROM platform AS lab
COPY --from=docker:29-cli@sha256:4e60c31615e83523afbb59773b25d055c0da9edcd5f80a4c6a6eebad49de1a25 /usr/local/bin/docker /usr/local/bin/docker
COPY --from=docker:29-cli@sha256:4e60c31615e83523afbb59773b25d055c0da9edcd5f80a4c6a6eebad49de1a25 /usr/local/libexec/docker/cli-plugins/docker-compose /usr/local/libexec/docker/cli-plugins/docker-compose
COPY aie /app/aie
COPY shopgen /app/shopgen
COPY evals /app/evals
COPY pyproject.toml /app/
CMD ["python", "-m", "aie.lab.worker"]

# mcp and coordinator: no lab code and no scenario answers.
FROM platform AS app
COPY aie/*.py /app/aie/

FROM node:24-slim@sha256:873f586f3794f52281bd039bf02c048a0be08fde619338f9941bad1eb6b34530 AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web ./
RUN npm run build

FROM platform AS api
COPY --from=web /web/dist /app/web
COPY aie/__init__.py aie/api.py aie/db.py aie/coordinator_modes.py /app/aie/
# Only the totals. results/raw names the true causes.
COPY results/summary.json /app/results/
CMD ["uvicorn", "aie.api:app", "--host", "0.0.0.0", "--port", "8300", "--log-level", "warning"]

FROM platform AS test
COPY docker/shop.txt docker/test.txt /tmp/
RUN pip install -r /tmp/shop.txt -r /tmp/test.txt
