FROM python:3.13.18-slim-trixie@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7 AS base

# UTC epoch of the signed package snapshot. Native build tools inherit it.
ARG SOURCE_DATE_EPOCH=1797462000

# Signed, dated indexes lock transitive OS dependencies on both architectures.
RUN rm /etc/apt/sources.list.d/debian.sources \
 && printf '%s\n' \
    'deb [check-valid-until=no signed-by=/usr/share/keyrings/debian-archive-keyring.gpg] https://snapshot.debian.org/archive/debian/20261216T230000Z/ trixie main' \
    'deb [check-valid-until=no signed-by=/usr/share/keyrings/debian-archive-keyring.gpg] https://snapshot.debian.org/archive/debian-security/20261216T230000Z/ trixie-security main' \
    > /etc/apt/sources.list

FROM base AS sqlite-build
WORKDIR /build
ADD --checksum=sha256:c3408626159420e3096ff78825648787eb92e3e1250ecbae1ea096cfeb1fd782 https://sqlite.org/2026/sqlite-amalgamation-3550000.zip sqlite.zip
RUN apt-get update && apt-get install --no-install-recommends -y gcc libc6-dev patchelf \
 && python -m zipfile -e sqlite.zip . \
 && cc -shared -fPIC -O2 -DSQLITE_THREADSAFE=1 -DSQLITE_ENABLE_COLUMN_METADATA \
       -Wl,-soname,libsqlite3.so.0 -Wl,-z,relro,-z,now -o libsqlite3.so.0 \
       sqlite-amalgamation-3550000/sqlite3.c -lm -ldl -lpthread \
 && cp "$(python -c 'import _sqlite3; print(_sqlite3.__file__)')" /build/ \
 && patchelf --replace-needed libsqlite3.so.0 /opt/zoom-capture/lib/libsqlite3.so.0 /build/_sqlite3.*.so

FROM base AS media-build
WORKDIR /build
ADD --checksum=sha256:1a4d394ae63d190a526cd052eb4415c156b5c5e2df37efab41a7de0b8fde2433 https://ffmpeg.org/releases/ffmpeg-9.1.tar.xz ffmpeg.tar.xz
RUN apt-get update && apt-get install --no-install-recommends -y gcc libc6-dev make nasm xz-utils \
 && tar -xf ffmpeg.tar.xz --strip-components=1 \
 && ./configure --disable-autodetect --disable-everything --disable-network --disable-doc --disable-debug \
       --disable-ffplay --enable-ffmpeg --enable-ffprobe --enable-protocol=file,pipe \
       --enable-indev=lavfi --enable-filter=sine,anullsrc,aselect,aresample,color \
       --enable-demuxer=mov --enable-muxer=ipod,mp4,hash,streamhash \
       --enable-decoder=aac,alac,mp3float,ac3,eac3,opus,flac,wrapped_avframe,pcm_u8,pcm_s16le,pcm_s16be,pcm_s24le,pcm_s24be,pcm_s32le,pcm_s32be,pcm_f32le,pcm_alaw,pcm_mulaw,adpcm_ima_qt \
       --enable-encoder=aac,pcm_s16le,mpeg4 \
 && make -j2 ffmpeg ffprobe

FROM base AS runtime-files
ENV PYTHONDONTWRITEBYTECODE=1
RUN apt-get update && apt-get -y upgrade \
 && test "$(dpkg-query -W -f='${Version}' libssl3t64)" = '3.5.10-1~deb13u1' \
 && python -c "import ssl; print(ssl.OPENSSL_VERSION); raise SystemExit(not ssl.OPENSSL_VERSION.startswith('OpenSSL 3.5.10 '))" \
 && groupadd --gid 10001 capture \
 && useradd --uid 10001 --gid 10001 --no-create-home --no-log-init --home-dir /nonexistent --shell /usr/sbin/nologin capture \
 && chage --lastday 2026-11-30 capture \
 && dpkg --purge mount apt libapt-pkg7.0 sqv debian-archive-keyring \
         libhogweed6t64 libnettle8t64 libseccomp2 liblz4-1 libxxhash0 \
         adduser passwd libsemanage2 libsemanage-common libsepol2 \
 && test -z "$(dpkg --audit)" \
 && test "$(id -u capture):$(id -g capture)" = "10001:10001" \
 && rm -rf /var/lib/apt/lists/* /var/log/apt/* \
 && rm -f /etc/shadow- /var/log/dpkg.log /var/log/alternatives.log /var/cache/ldconfig/aux-cache
COPY --from=sqlite-build /build/libsqlite3.so.0 /opt/zoom-capture/lib/libsqlite3.so.0
COPY --from=sqlite-build /build/_sqlite3.*.so /usr/local/lib/python3.13/lib-dynload/
COPY --from=media-build /build/ffmpeg /build/ffprobe /usr/local/bin/
COPY --from=media-build /build/COPYING.LGPLv2.1 /usr/local/share/doc/ffmpeg/COPYING.LGPLv2.1
RUN python -c "import pathlib,sqlite3; print(sqlite3.sqlite_version); assert sqlite3.sqlite_version == '3.55.0' and '/opt/zoom-capture/lib/libsqlite3.so.0' in pathlib.Path('/proc/self/maps').read_text()"
WORKDIR /app
COPY requirements-wheels.txt .
RUN python -m pip install --no-compile --no-cache-dir --disable-pip-version-check --require-hashes -r requirements-wheels.txt \
 && python -m pip check \
 && python -m pip uninstall --yes pip \
 && rm -r /usr/local/lib/python3.13/ensurepip
# Copy the complete package-managed filesystem and metadata after the purge.
# The shipped OCI layers then contain only the installed runtime payload.
FROM scratch AS runtime
COPY --from=runtime-files / /
ARG VCS_REF=unknown
LABEL org.opencontainers.image.title="Zoom Capture" \
      org.opencontainers.image.source="https://github.com/payown/Zoom-Capture" \
      org.opencontainers.image.base.name="docker.io/library/python:3.13.18-slim-trixie" \
      org.opencontainers.image.revision=${VCS_REF}
ENV PATH=/usr/local/bin:/usr/local/sbin:/usr/sbin:/usr/bin:/sbin:/bin LANG=C.UTF-8 \
    PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    ZOOM_CAPTURE_CONTAINER=1 ZOOM_CAPTURE_STATE_DIR=/data/state \
    ZOOM_CAPTURE_REVISION=${VCS_REF}
WORKDIR /app
COPY *.py ./
COPY templates/ templates/
COPY static/ static/
USER 10001:10001
STOPSIGNAL SIGTERM
HEALTHCHECK --interval=30s --timeout=10s --start-period=60s --retries=3 CMD ["python","container_runtime.py","health"]
ENTRYPOINT ["python","service.py"]
CMD ["serve"]
