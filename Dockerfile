FROM python:3.13-slim
WORKDIR /srv
RUN pip install --no-cache-dir uv
COPY pyproject.toml uv.lock ./
RUN UV_PYTHON_PREFERENCE=only-system uv sync --frozen --no-dev
COPY app ./app
COPY ["FDE data pack", "./FDE data pack"]
ENV PATH="/srv/.venv/bin:$PATH" PYTHONUNBUFFERED=1
USER nobody
CMD ["python", "-m", "app.server"]
