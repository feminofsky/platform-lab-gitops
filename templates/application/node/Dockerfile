FROM node:24-alpine@sha256:deb5d6677935319519001805859a80efb24b45a7e9e291f574809f3b938eba6f AS base
WORKDIR /app
COPY server.mjs .

FROM base AS test
COPY server.test.mjs .
RUN node --test

FROM base
ARG REVISION=dev
ENV REVISION=${REVISION}
LABEL org.opencontainers.image.source="https://github.com/feminofsky/__APP__" \
      org.opencontainers.image.revision="${REVISION}"
USER 65532:65532
EXPOSE 8080
ENTRYPOINT ["node", "server.mjs"]
