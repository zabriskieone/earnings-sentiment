# EarningsPulse on the web: the app and its engine in one container (Google Cloud Run).
# Build from the repository root:  docker build -f packaging/web/Dockerfile -t earningspulse-web .
# Needs at run time: SEC_USER_AGENT ("Name contact@email"), and EARNINGSPULSE_DATA_DIR on lasting storage.

# 1. the web app (the same React app as on the Mac, built in web mode)
FROM node:22-slim AS app
WORKDIR /build/desktop
COPY desktop/package.json desktop/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY desktop/ ./
RUN VITE_WEB=1 npx vite build --outDir dist-web --emptyOutDir

# 2. the engine
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 \
    EP_WEB=1 EP_WEB_STATIC=/app/web EARNINGSPULSE_MODELS_DIR=/app/models EARNINGSPULSE_DATA_DIR=/data PORT=8080
WORKDIR /app
COPY requirements.txt pyproject.toml README.md LICENSE ./
# the Streamlit dashboard isn't part of the web server
RUN grep -v -i '^streamlit' requirements.txt > /tmp/req.txt && pip install -r /tmp/req.txt
COPY src ./src
RUN pip install --no-deps . \
 && python -c "from earnings_sentiment import models; models.download('finbert'); print(models.installed_models())"
COPY --from=app /build/desktop/dist-web /app/web
RUN useradd --create-home --uid 1000 app && mkdir -p /data && chown -R app /data /app
USER app
EXPOSE 8080
CMD ["python", "-m", "earnings_sentiment.server"]
