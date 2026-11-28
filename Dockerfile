FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends tzdata && rm -rf /var/lib/apt/lists/*
ENV TZ=Europe/Prague PYTHONUNBUFFERED=1 DATA_DIR=/app/data SITE_DIR=/app/site
WORKDIR /app
COPY atletika_tool.py server.py ./
COPY site ./site
COPY data ./data
EXPOSE 8080
HEALTHCHECK --interval=60s --timeout=5s CMD python -c "import urllib.request;urllib.request.urlopen('http://localhost:8080/')"
CMD ["python", "server.py"]
