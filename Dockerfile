ARG BASE_IMAGE=python:3.11-slim
FROM ${BASE_IMAGE}

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV VIRTUAL_ENV=/opt/mini-coagent-venv
ENV PATH="${VIRTUAL_ENV}/bin:${PATH}"

USER root
WORKDIR /workspace

RUN if ! command -v bash >/dev/null 2>&1; then \
        apt-get update \
        && apt-get install -y --no-install-recommends bash \
        && rm -rf /var/lib/apt/lists/*; \
    fi

COPY requirements.txt .
RUN python3 -m venv "${VIRTUAL_ENV}" \
    && python -m pip install --no-cache-dir --upgrade pip \
    && python -m pip install --no-cache-dir -r requirements.txt

COPY . .

CMD ["bash", "scripts/run_all.sh"]
