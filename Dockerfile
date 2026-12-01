FROM python:3.13.18-slim-trixie@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7 AS base

# Signed, dated indexes lock transitive OS dependencies on both architectures.
RUN rm /etc/apt/sources.list.d/debian.sources \
 && printf '%s\n' \
    'deb [check-valid-until=no signed-by=/usr/share/keyrings/debian-archive-keyring.gpg] https://snapshot.debian.org/archive/debian/20261129T000000Z/ trixie main' \
    'deb [check-valid-until=no signed-by=/usr/share/keyrings/debian-archive-keyring.gpg] https://snapshot.debian.org/archive/debian-security/20261129T000000Z/ trixie-security main' \
    > /etc/apt/sources.list

FROM base AS sqlite-build
WORKDIR /build
ADD --checksum=sha256:0a9c8e34352dad46006aa82836d5383bff9dc6bc9ce5a60553c05aa30e6ad1f9 https://sqlite.org/2026/sqlite-amalgamation-3540100.zip sqlite.zip
RUN apt-get update && apt-get install --no-install-recommends -y gcc libc6-dev \
 && python -m zipfile -e sqlite.zip . \
 && cc -shared -fPIC -O2 -DSQLITE_THREADSAFE=1 -DSQLITE_ENABLE_COLUMN_METADATA \
       -Wl,-soname,libsqlite3.so.0 -Wl,-z,relro,-z,now -o libsqlite3.so.0 \
       sqlite-amalgamation-3540100/sqlite3.c -lm -ldl -lpthread

FROM base AS runtime
ARG VCS_REF=unknown
LABEL org.opencontainers.image.title="Zoom Capture" \
      org.opencontainers.image.source="https://github.com/payown/Zoom-Capture" \
      org.opencontainers.image.revision=${VCS_REF}
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    ZOOM_CAPTURE_CONTAINER=1 ZOOM_CAPTURE_STATE_DIR=/data/state \
    ZOOM_CAPTURE_REVISION=${VCS_REF}
RUN apt-get update \
 && apt-get install --no-install-recommends -y ffmpeg=7:7.1.5-0+deb13u1 \
 && rm -rf /var/lib/apt/lists/* \
 && groupadd --gid 10001 capture \
 && useradd --uid 10001 --gid 10001 --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin capture
COPY --from=sqlite-build /build/libsqlite3.so.0 /usr/local/lib/libsqlite3.so.0
RUN ldconfig && python -c "import sqlite3; assert sqlite3.sqlite_version == '3.54.1'"
WORKDIR /app
COPY requirements-wheels.txt .
RUN python -m pip install --no-cache-dir --disable-pip-version-check --require-hashes -r requirements-wheels.txt \
 && python -m pip check
COPY *.py ./
COPY templates/ templates/
COPY static/ static/
USER 10001:10001
STOPSIGNAL SIGTERM
HEALTHCHECK --interval=30s --timeout=10s --start-period=60s --retries=3 CMD ["python","container_runtime.py","health"]
ENTRYPOINT ["python","service.py"]
CMD ["serve"]
