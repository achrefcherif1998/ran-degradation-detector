FROM python:3.11-slim

WORKDIR /app
COPY pyproject.toml ./
COPY src ./src
COPY config ./config
COPY docs/m5b/eval_published.json ./docs/m5b/eval_published.json
COPY docs/m7/eval_published.json ./docs/m7/eval_published.json
# Editable install: the generator reads config/ relative to the source tree.
RUN pip install --no-cache-dir -e .
