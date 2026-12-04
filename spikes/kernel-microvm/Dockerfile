# Spike image reader-kmv:spike: today's kernel image plus numpy and pandas (hash-pinned binary wheels), so that every
# arm runs the same bytes. BASE is reader-kernel:local when it exists; run.sh never rebuilds or retags that tag (the live
# `reader` project uses it) and builds sandbox/ as reader-kmv-base:spike instead when it is missing.
# Setuid/setgid bits are stripped (README rule 1): arm B has no `no-new-privileges`, so a setuid binary would be a
# path to uid 0 inside the VM. Proposed for sandbox/ in the OPS-SANDBOX revision; every arm runs the stripped image.
ARG BASE=reader-kernel:local
FROM ${BASE}
USER 0:0
COPY requirements.lock /opt/reader-kmv/requirements.lock
RUN pip install --no-cache-dir --require-hashes --no-deps --only-binary=:all: -r /opt/reader-kmv/requirements.lock \
 && pip check \
 && rm -rf /root/.cache \
 && find / -xdev -type f -perm /6000 -exec chmod ug-s {} + \
 && chown -R root:root /usr/local && chmod -R go-w /usr/local
USER 1000:1000
