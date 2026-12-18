FROM python:3.14-alpine@sha256:f7fe79c2ed17558835aaeeaa1a5236a14834ce5341bd1ef89d93646b9feaa7b3 AS base
WORKDIR /app
COPY server.py .

# Prepare the target filesystem with native tools, including when cross-building.
FROM --platform=$BUILDPLATFORM python:3.14-alpine@sha256:f7fe79c2ed17558835aaeeaa1a5236a14834ce5341bd1ef89d93646b9feaa7b3 AS runtime
COPY --from=base / /rootfs/
ARG TARGETARCH
RUN case "$TARGETARCH" in amd64) arch=x86_64 ;; arm64) arch=aarch64 ;; *) exit 1 ;; esac && \
    apk_target() { apk --root /rootfs --arch "$arch" --no-network "$@"; } && \
    keep=$(apk_target info | grep -vxF -e .python-rundeps -e sqlite-libs) && \
    apk_target add --no-scripts $keep && apk_target del --no-scripts .python-rundeps sqlite-libs && \
    rm -rf /rootfs/usr/local/lib/python3.14/sqlite3 /rootfs/usr/local/lib/python3.14/lib-dynload/_sqlite3* && \
    rm -rf /rootfs/usr/local/bin/pip* /rootfs/usr/local/lib/python3.14/ensurepip \
           /rootfs/usr/local/lib/python3.14/site-packages/pip*

# Neither service needs a shell or BusyBox utilities. Keep the TLS bundle
# and runtime libraries. Operate on the target package database offline.
RUN case "$TARGETARCH" in amd64) arch=x86_64 ;; arm64) arch=aarch64 ;; *) exit 1 ;; esac && \
    apk_target() { apk --root /rootfs --arch "$arch" --no-network "$@"; } && \
    keep=$(apk_target info | grep -vxF -e busybox -e busybox-binsh -e ssl_client) && \
    apk_target add --no-scripts $keep && \
    apk_target del --no-scripts --rdepends busybox busybox-binsh ssl_client && \
    test ! -e /rootfs/bin/busybox && test ! -e /rootfs/usr/bin/ssl_client && \
    test -s /rootfs/etc/ssl/certs/ca-certificates.crt && \
    test -s /rootfs/lib/apk/db/installed

FROM scratch AS server
COPY --from=runtime /rootfs/ /
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1

FROM server AS test
COPY test_server.py .
RUN ["python3", "-m", "unittest", "-v"]

FROM server
ARG REVISION=dev
ENV REVISION=${REVISION}
LABEL org.opencontainers.image.source="https://github.com/feminofsky/__APP__" \
      org.opencontainers.image.revision="${REVISION}"
USER 65532:65532
EXPOSE 8080
ENTRYPOINT ["/usr/local/bin/python3", "server.py"]
