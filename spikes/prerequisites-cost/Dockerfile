# Spike image (never shipped): one L02 compile of the joint prerequisites-cost / principle-pair-cost spike through the
# Agent SDK, pinned to the version the server ships (server/pyproject.toml: claude-agent-sdk==0.2.187, CLI 2.1.330).
# The token arrives on stdin and is exported only inside the container's process tree (never in `docker inspect`),
# as spikes/compile-cost does. The whole run is capped by `timeout -s KILL` (seconds in CAP_S).
FROM python:3.14-slim-trixie
LABEL prereq-cost="1"
RUN pip install --no-cache-dir claude-agent-sdk==0.2.187 && useradd -m -u 1000 worker
COPY pipeline.py prompts.py rules.py /app/
USER worker
WORKDIR /home/worker
ENTRYPOINT ["sh", "-c", "IFS= read -r CLAUDE_CODE_OAUTH_TOKEN && export CLAUDE_CODE_OAUTH_TOKEN && cd /app && exec timeout -s KILL \"${CAP_S:-5400}\" python pipeline.py \"$@\"", "--"]
