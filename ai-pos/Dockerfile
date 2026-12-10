FROM python:3.12-slim

WORKDIR /opt/ai-pos

RUN pip install --no-cache-dir uv

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

COPY . .

ENV PYTHONPATH=/opt/ai-pos/src:/opt/ai-pos/packages:/opt/ai-pos/apps/api:/opt/ai-pos/apps/worker
ENV AIPOS_FAKE_LLM=1
ENV PYTHONUNBUFFERED=1

ENTRYPOINT ["sh", "scripts/entrypoint.sh"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
