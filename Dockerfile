FROM --platform=$BUILDPLATFORM python:3.11-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates \
    && rm -rf /var/lib/apt/lists/*

COPY . /app

RUN pip install --no-cache-dir -e ".[dev]"

# Default local provider endpoints can still be overridden at runtime.
ENV OLLAMA_BASE_URL="http://localhost:11434/v1"
ENV LMSTUDIO_BASE_URL="http://localhost:1234/v1"

EXPOSE 2024

CMD ["langgraph", "dev", "--host", "0.0.0.0"]
