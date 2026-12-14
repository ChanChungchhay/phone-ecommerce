# syntax=docker/dockerfile:1
ARG PYTHON_IMAGE=python:3.12-slim-bookworm
FROM ${PYTHON_IMAGE} AS wheels

WORKDIR /build
RUN apt-get update \
    && apt-get install -y --no-install-recommends default-libmysqlclient-dev gcc libc6-dev pkg-config \
    && rm -rf /var/lib/apt/lists/*
COPY backend/requirements.txt deploy/backend-constraints.txt ./
RUN python -m pip install --no-cache-dir --upgrade pip==26.3.1 \
    && python -m pip wheel --no-cache-dir --wheel-dir /wheels -r requirements.txt -c backend-constraints.txt pip==26.3.1 gunicorn==26.0.0

FROM ${PYTHON_IMAGE}

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DJANGO_DEBUG=0

WORKDIR /app
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates libmariadb3 \
    && rm -rf /var/lib/apt/lists/*

COPY backend/requirements.txt deploy/backend-constraints.txt /app/
RUN --mount=type=bind,from=wheels,source=/wheels,target=/wheels \
    python -m pip install --no-cache-dir --no-index --find-links=/wheels --upgrade pip==26.3.1 \
    && python -m pip install --no-cache-dir --no-index --find-links=/wheels -r requirements.txt -c backend-constraints.txt gunicorn==26.0.0 \
    && python -m pip check

RUN useradd --create-home --uid 10001 smcs \
    && mkdir -p /app/staticfiles /app/media \
    && chown -R smcs:smcs /app
COPY --chown=smcs:smcs backend /app
COPY --chmod=755 deploy/staging-entrypoint.sh /usr/local/bin/smcs-staging-entrypoint

USER smcs
EXPOSE 8000
CMD ["gunicorn", "--bind", "0.0.0.0:8000", "smcs.wsgi:application"]
