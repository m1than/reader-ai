# Spike image reader-kmv:spike: today's kernel image plus numpy and pandas (hash-pinned binary wheels), so that every
# arm runs the same bytes. BASE is reader-kernel:local when it exists; run.sh never rebuilds or retags that tag (the live
# `reader` project uses it) and builds sandbox/ as reader-kmv-base:spike instead when it is missing.
ARG BASE=reader-kernel:local
FROM ${BASE}
USER 0:0
COPY requirements.lock /opt/reader-kmv/requirements.lock
RUN pip install --no-cache-dir --require-hashes --no-deps --only-binary=:all: -r /opt/reader-kmv/requirements.lock \
 && pip check \
 && rm -rf /root/.cache \
 && chown -R root:root /usr/local && chmod -R go-w /usr/local
USER 1000:1000
