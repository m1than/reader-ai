#!/usr/local/bin/python3 -I
"""Health command of reader-kernel:local (OPS-SANDBOX FR-SANDBOX-7): exit 0 only when the supervisor reports
`gateway: up` within 2 s. Prints one word: the state, `unreachable` or `unknown`. In token mode (a valid
/run/reader/token, FR-SANDBOX-4 (e)) the request carries `Authorization: token <t>`."""

import json
import os
import re
import sys
import urllib.request

headers = {}
try:
    fd = os.open("/run/reader/token", os.O_RDONLY | os.O_NOFOLLOW)
    try:
        match = re.fullmatch(rb"([A-Za-z0-9_-]{43})\n?", os.read(fd, 64))
    finally:
        os.close(fd)
    if match:
        headers["Authorization"] = "token " + match.group(1).decode("ascii")
except OSError:
    pass

try:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    request = urllib.request.Request("http://127.0.0.1:8889/control/state", headers=headers)
    with opener.open(request, timeout=2) as resp:
        state = str(json.loads(resp.read(1024)).get("gateway", "unknown"))
except (OSError, ValueError):
    state = "unreachable"
if state not in ("starting", "up", "exiting", "unreachable"):
    state = "unknown"
print(state)
sys.exit(0 if state == "up" else 1)
