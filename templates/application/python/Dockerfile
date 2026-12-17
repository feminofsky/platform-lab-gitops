FROM python:3.14-alpine@sha256:f7fe79c2ed17558835aaeeaa1a5236a14834ce5341bd1ef89d93646b9feaa7b3 AS base
WORKDIR /app
COPY server.py .

FROM base AS test
COPY test_server.py .
RUN python3 -m unittest -v

FROM base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
ARG REVISION=dev
ENV REVISION=${REVISION}
LABEL org.opencontainers.image.source="https://github.com/feminofsky/__APP__" \
      org.opencontainers.image.revision="${REVISION}"
USER 65532:65532
EXPOSE 8080
ENTRYPOINT ["python3", "server.py"]
