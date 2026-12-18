# Landmark: the API and the workers share this image.
#   docker build -t landmark .
#   docker run -p 8080:8080 -e LANDMARK_INLINE_WORKERS=1 landmark
# Playwright's image already has Chromium and the libraries it needs.
FROM mcr.microsoft.com/playwright/python:v1.58.0-noble

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    LANDMARK_DATA_DIR=/tmp/landmark \
    # The container is the security boundary; Chromium's own sandbox needs privileges containers don't get.
    LANDMARK_CHROMIUM_SANDBOX=0 \
    PORT=8080

WORKDIR /app
COPY pyproject.toml README.md LICENSE THIRD_PARTY_NOTICES.md ./
COPY landmark ./landmark
COPY web ./web
COPY cases ./cases
COPY evidence ./evidence
COPY benchmark ./benchmark
COPY evaluation ./evaluation
RUN pip install ".[service]" && rm -rf /app/build

USER pwuser
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request,os; urllib.request.urlopen(f'http://127.0.0.1:{os.environ[\"PORT\"]}/healthz')"
CMD ["landmark-service", "api"]
