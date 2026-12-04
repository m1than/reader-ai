# reader-kernel-fwd:local — the kernel forwarder of runtime B (spec/modules/OPS-DEPLOY.yaml FR-DEPLOY-17, ADR-0042
# Reach). One stage on a pinned distroless Python 3 image: no shell, no package manager, non-root user 65532. It
# copies exactly the forwarder script; nothing runs at build time. Build context: the repository root (compose's
# `x-kernel-fwd` build), narrowed to that one file by kernel-fwd.Dockerfile.dockerignore.
# Digest: the multi-platform index of gcr.io/distroless/python3-debian13:nonroot (linux/arm64/v8 included), read
# with `docker buildx imagetools inspect` on 2026-12-04.
FROM gcr.io/distroless/python3-debian13:nonroot@sha256:72de1dda9d4c52c370e2ef2d93c28e3e1a8193c92058b7dfa42bace38a83d114

COPY deploy/images/kernel_fwd.py /opt/reader/kernel_fwd.py

USER 65532:65532
ENTRYPOINT ["python3", "-I", "/opt/reader/kernel_fwd.py"]
