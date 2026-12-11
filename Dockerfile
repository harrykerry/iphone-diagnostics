# Optional container image. See the Docker section of README.md first -
# USB access only works where the host's usbmuxd socket can be mounted,
# which in practice means a Linux host.

FROM debian:bookworm-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
        python3 \
        libimobiledevice-utils \
        ideviceinstaller \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY server.py ./
COPY static ./static

# Bind to all interfaces *inside the container* so the published port works.
# The port is still published to 127.0.0.1 only - see compose.yaml.
ENV IDEVICE_DASH_HOST=0.0.0.0 \
    IDEVICE_DASH_PORT=8787

EXPOSE 8787

CMD ["python3", "server.py"]
