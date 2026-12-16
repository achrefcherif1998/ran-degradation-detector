FROM python:3.11-slim

WORKDIR /app
COPY pyproject.toml ./
COPY src ./src
COPY config ./config
# Editable install: the generator reads config/ relative to the source tree.
RUN pip install --no-cache-dir -e .
