FROM python:3.11-slim

WORKDIR /app
RUN pip install --no-cache-dir streamlit plotly httpx numpy==2.4.6 pandas==3.1.2
COPY dashboard ./dashboard
EXPOSE 8501
HEALTHCHECK --interval=10s --timeout=5s --retries=10 CMD python -c "import urllib.request as u; u.urlopen('http://localhost:8501/_stcore/health')"
CMD ["streamlit", "run", "dashboard/app.py", "--server.port=8501", "--server.address=0.0.0.0", "--browser.gatherUsageStats=false"]
