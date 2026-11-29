FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt ./
RUN apt-get update && apt-get install -y --no-install-recommends util-linux \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir -r requirements.txt \
    && useradd --uid 1000 --create-home jobhunter \
    && mkdir -p /app/data /app/rapports /app/packs /app/logs \
    && chown -R jobhunter:jobhunter /app
COPY --chown=jobhunter:jobhunter . /app
USER jobhunter
EXPOSE 8765
HEALTHCHECK --interval=60s --timeout=5s --start-period=15s --retries=3 CMD python scripts/healthcheck.py --url http://127.0.0.1:8765/api/status || exit 1
CMD ["python", "-m", "jobwatch.web", "--host", "0.0.0.0", "--port", "8765", "--no-browser"]
