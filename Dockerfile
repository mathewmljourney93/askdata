FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml ./
COPY src ./src
RUN pip install --no-cache-dir .
COPY config ./config
COPY data/chinook.sqlite ./data/chinook.sqlite
ENV ASKDATA_DB=/app/data/chinook.sqlite \
    ASKDATA_TRACES_DB=/tmp/traces.sqlite \
    PORT=8080
EXPOSE 8080
USER nobody
CMD ["sh", "-c", "uvicorn askdata.api:app_factory --factory --host 0.0.0.0 --port ${PORT}"]
