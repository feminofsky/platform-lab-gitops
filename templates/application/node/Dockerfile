FROM node:24-alpine@sha256:deb5d6677935319519001805859a80efb24b45a7e9e291f574809f3b938eba6f AS base
WORKDIR /app
COPY server.mjs .

FROM base AS test
COPY server.test.mjs .
RUN node --test

# Prepare the target filesystem with native tools, including when cross-building.
FROM --platform=$BUILDPLATFORM node:24-alpine@sha256:deb5d6677935319519001805859a80efb24b45a7e9e291f574809f3b938eba6f AS runtime
COPY --from=base / /rootfs/
ARG TARGETARCH
RUN rm -rf /rootfs/usr/local/lib/node_modules /rootfs/opt/yarn* \
           /rootfs/usr/local/bin/npm /rootfs/usr/local/bin/npx /rootfs/usr/local/bin/yarn* \
           /rootfs/usr/local/bin/corepack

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

FROM scratch
COPY --from=runtime /rootfs/ /
WORKDIR /app
ARG REVISION=dev
ENV REVISION=${REVISION}
LABEL org.opencontainers.image.source="https://github.com/feminofsky/__APP__" \
      org.opencontainers.image.revision="${REVISION}"
USER 65532:65532
EXPOSE 8080
ENTRYPOINT ["/usr/local/bin/node", "server.mjs"]
