FROM node:22-bookworm-slim

ARG VERSION=dev
LABEL org.opencontainers.image.title="mediasorter" \
      org.opencontainers.image.description="Auto-classify and rename video, music, audiobooks, documents and ROMs on a NAS" \
      org.opencontainers.image.version="${VERSION}"

RUN apt-get update \
 && apt-get install -y --no-install-recommends python3 python3-pip ffmpeg libchromaprint-tools libimage-exiftool-perl poppler-utils ca-certificates curl \
 && rm -rf /var/lib/apt/lists/* \
 && npm install -g igir \
 && npm cache clean --force

COPY requirements.txt /app/requirements.txt
RUN pip3 install --no-cache-dir --break-system-packages -r /app/requirements.txt

WORKDIR /app
COPY app ./app
COPY defaults ./defaults

ENV BEETSDIR=/config/beets \
    HOME=/config \
    PYTHONUNBUFFERED=1

EXPOSE 8765
HEALTHCHECK --interval=60s --timeout=5s --start-period=30s CMD curl -fs http://127.0.0.1:8765/healthz || exit 1
CMD ["python3", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8765"]
