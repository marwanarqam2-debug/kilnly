# Kilnly is stdlib-only, so the image is just Python plus the package.
FROM python:3.12-slim

WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip install --no-cache-dir . \
    && useradd --create-home kilnly \
    && mkdir -p /data \
    && chown kilnly:kilnly /data

USER kilnly
VOLUME ["/data"]
ENTRYPOINT ["kilnly", "--db", "/data/kilnly.db"]
CMD ["--help"]
