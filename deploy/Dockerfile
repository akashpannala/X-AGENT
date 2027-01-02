FROM node:24-slim AS dashboard-build

WORKDIR /app

ARG VITE_SUPABASE_URL=""
ARG VITE_SUPABASE_PUBLISHABLE_KEY=""
ARG VITE_API_BASE="/api"
ENV VITE_SUPABASE_URL=$VITE_SUPABASE_URL \
    VITE_SUPABASE_PUBLISHABLE_KEY=$VITE_SUPABASE_PUBLISHABLE_KEY \
    VITE_API_BASE=$VITE_API_BASE

COPY services/dashboard/package.json services/dashboard/package-lock.json ./
RUN npm ci
COPY services/dashboard/ ./
RUN npm run build

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        nginx \
        supervisor \
        git \
        ca-certificates \
        curl \
        libgomp1 \
    && rm -rf /var/lib/apt/lists/* \
    && rm -f /etc/nginx/sites-enabled/default

WORKDIR /opt/cyberguardian

COPY services/api ./api
COPY services/model_api ./model-api
COPY services/connector ./connector
COPY services/shiftleft ./shiftleft
COPY services/collector ./collector
COPY services/agents ./agents
COPY services/detector ./detector
COPY model/runtime /models/runtime

RUN python -m venv /opt/cyberguardian/venvs/api \
    && /opt/cyberguardian/venvs/api/bin/pip install --upgrade pip \
    && /opt/cyberguardian/venvs/api/bin/pip install ./api
RUN python -m venv /opt/cyberguardian/venvs/model-api \
    && /opt/cyberguardian/venvs/model-api/bin/pip install --upgrade pip \
    && /opt/cyberguardian/venvs/model-api/bin/pip install ./model-api
RUN python -m venv /opt/cyberguardian/venvs/connector \
    && /opt/cyberguardian/venvs/connector/bin/pip install --upgrade pip \
    && /opt/cyberguardian/venvs/connector/bin/pip install ./shiftleft \
    && /opt/cyberguardian/venvs/connector/bin/pip install ./connector \
    && /opt/cyberguardian/venvs/connector/bin/pip install "ruff==0.8.4"
RUN python -m venv /opt/cyberguardian/venvs/detector \
    && /opt/cyberguardian/venvs/detector/bin/pip install --upgrade pip \
    && /opt/cyberguardian/venvs/detector/bin/pip install ./detector
RUN python -m venv /opt/cyberguardian/venvs/collector \
    && /opt/cyberguardian/venvs/collector/bin/pip install --upgrade pip \
    && /opt/cyberguardian/venvs/collector/bin/pip install ./collector
RUN python -m venv /opt/cyberguardian/venvs/agents \
    && /opt/cyberguardian/venvs/agents/bin/pip install --upgrade pip \
    && /opt/cyberguardian/venvs/agents/bin/pip install ./agents

COPY --from=dashboard-build /app/dist /usr/share/nginx/html
COPY deploy/nginx.conf /etc/nginx/conf.d/default.conf
COPY deploy/supervisord.conf /etc/supervisor/cyberguardian.conf

EXPOSE 80

CMD ["/usr/bin/supervisord", "-n", "-c", "/etc/supervisor/cyberguardian.conf"]
