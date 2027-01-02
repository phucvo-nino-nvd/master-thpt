FROM python:3.14-slim@sha256:6d1ef73b35eb9aa9e2e268517bc82e2e8ec7a74dbac397b46c70b020331084d0

WORKDIR /app/backend

COPY --from=ghcr.io/astral-sh/uv:0.14.0@sha256:63f073253f2826c7776cfd6072c08003422c4ada0ed87c7edc734ad2358f2c7f /uv /bin/uv

COPY requirements.txt constraints.txt .
RUN uv pip install --system --no-cache -r requirements.txt -c constraints.txt \
    && uv pip check --system

COPY . .

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD ["python", "scripts/healthcheck.py"]

CMD ["uvicorn", "api.router:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
