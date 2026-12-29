FROM python:3.13-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
RUN pip install --no-cache-dir uv==0.14.0
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY parcelmend parcelmend
COPY migrations migrations
COPY alembic.ini ./
RUN uv sync --frozen --no-dev && useradd --create-home app
USER app
ENV PATH="/app/.venv/bin:$PATH"
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --start-period=30s --retries=5 \
  CMD python -c "import os,urllib.request as u; u.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\",\"8000\")}/api/health', timeout=2)"
# Proxy headers are read by our own code, which knows how many proxies to trust
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn parcelmend.main:app --host 0.0.0.0 --port ${PORT:-8000} --no-proxy-headers"]
