FROM python:3.11-slim

WORKDIR /app
COPY pyproject.toml ./
COPY src ./src
COPY config ./config
RUN pip install --no-cache-dir -e .
EXPOSE 8000
HEALTHCHECK --interval=5s --timeout=5s --retries=10 CMD python -c "import urllib.request as u; u.urlopen('http://localhost:8000/health')"
CMD ["uvicorn", "ran_api.app:app", "--host", "0.0.0.0", "--port", "8000"]
