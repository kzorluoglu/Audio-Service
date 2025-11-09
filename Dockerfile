FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    UVICORN_WORKERS=1 \
    STT_MODEL=small \
    STT_COMPUTE_TYPE=int8 \
    STT_LANGUAGE=auto

RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg curl ca-certificates libsndfile1 && \
    rm -rf /var/lib/apt/lists/*

# Install server deps
RUN pip install --no-cache-dir \
    fastapi==0.115.2 uvicorn[standard]==0.31.1 \
    faster-whisper==1.0.3 python-multipart==0.0.9 soundfile==0.12.1 \
    requests==2.32.3

# Install Piper binary (latest release)
RUN mkdir -p /opt/piper && \
    curl -sL https://github.com/rhasspy/piper/releases/latest/download/piper_linux_x86_64.tar.gz \
      -o /tmp/piper.tar.gz && \
    tar -xzf /tmp/piper.tar.gz -C /opt/piper --strip-components=1 && \
    ln -s /opt/piper/piper /usr/local/bin/piper

WORKDIR /app
COPY server /app/server

# Create voices dir; include default voices and allow volume usage
RUN mkdir -p /voices
COPY docker/voices/ /voices/
VOLUME ["/voices"]

EXPOSE 8001
CMD ["uvicorn", "server.main:app", "--host", "0.0.0.0", "--port", "8001"]
