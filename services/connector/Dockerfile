FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends git ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY shiftleft/pyproject.toml /tmp/shiftleft/pyproject.toml
COPY connector/pyproject.toml /tmp/connector/pyproject.toml
RUN pip install --upgrade pip \
    && pip install --index-url https://download.pytorch.org/whl/cpu torch \
    && python -c "import subprocess, tomllib; deps = []; [(deps.extend(tomllib.load(open(path, 'rb'))['project']['dependencies']), deps.extend(tomllib.load(open(path, 'rb'))['project']['optional-dependencies'].get(extra, []))) for path, extra in [('/tmp/shiftleft/pyproject.toml', 'model'), ('/tmp/connector/pyproject.toml', 'quality')]]; subprocess.check_call(['pip', 'install', *deps])"

COPY shiftleft /app/shiftleft
COPY connector /app/connector
RUN pip install --no-deps /app/shiftleft /app/connector

CMD ["cyberguardian-connector"]
