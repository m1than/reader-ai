# Spike image (never shipped): python 3.14 + claude-agent-sdk at SRV-AGENT's pin (bounds.sdk_version 0.2.187, its
# bundled CLI 2.1.330; probe.py's env row records both and the verdict voids the run on any other). probe.py is
# mounted read-only at run time. The token arrives on stdin and is exported only inside the container's process tree,
# so it never appears in `docker inspect` (Config.Env).
FROM python:3.14-slim-trixie
RUN pip install --no-cache-dir claude-agent-sdk==0.2.187 && useradd -m -u 1000 worker
LABEL thinking-probe=1
USER worker
WORKDIR /home/worker
