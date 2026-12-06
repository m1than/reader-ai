"""The kernel forwarder of runtime B (spec/modules/OPS-DEPLOY.yaml FR-DEPLOY-17; ADR-0042 Reach).

Under B each kernel runs in an apple/container VM that publishes its gateway (8888) and control endpoint
(8889) on the host's 127.0.0.1 (OPS-CLI FR-CLI-26). One forwarder per kernel service joins the kernel's
existing internal network under the kernel's service name, so callers keep dialling `kernel-<x>:8888` and
`:8889`, and relays each connection to the fixed destination host below on the port fixed for it at start:

    kernel_fwd.py --alias <kernel service name> --map 8888:<gateway port> --map 8889:<control port>
    kernel_fwd.py --health

It listens only on the alias's address (never 0.0.0.0, never its second network), parses nothing (bytes are
copied both ways, half-closes are passed on), holds at most 64 open connections per listener and closes
further ones at once, logs counts and errors only, and is fail-stop: a failed resolution or bind, or any
exception in an accept loop, ends the process with exit 1 (`restart: always` brings it back). Wrong arguments
exit 2. Standard library only.
"""

import asyncio
import contextlib
import ipaddress
import itertools
import logging
import re
import socket
import sys
import time
from collections.abc import Sequence

DESTINATION = "host.docker.internal"  # the one destination host; never an argument (ADR-0042 Reach)
LISTEN_PORTS = (8888, 8889)
MAX_CONNECTIONS = 64  # per listener (structural bound, FR-DEPLOY-17 b)
CONNECT_TIMEOUT_S = 10.0
CLOSE_TIMEOUT_S = 10.0  # a closing connection's tail is sent within this or aborted (FR-DEPLOY-19 c)
HEALTH_TIMEOUT_S = 2.0
CHUNK = 65536
PORT_MIN, PORT_MAX = 1024, 65535
ALIAS = re.compile(r"[a-z0-9][a-z0-9-]{0,62}")
PORT = re.compile(r"[1-9][0-9]{3,4}")
USAGE = "usage: kernel_fwd.py --alias <name> --map 8888:<port> --map 8889:<port> | --health"

log = logging.getLogger("kernel_fwd")


class UsageError(Exception):
    """Arguments outside the one accepted form; exit 2."""


def parse_args(argv: Sequence[str]) -> tuple[str, dict[int, int]] | None:
    """(alias, {listen port: destination port}), or None for `--health`. Raises UsageError otherwise."""
    if list(argv) == ["--health"]:
        return None
    if len(argv) != 6 or argv[0] != "--alias" or argv[2] != "--map" or argv[4] != "--map":
        raise UsageError
    alias = argv[1]
    if not ALIAS.fullmatch(alias):
        raise UsageError
    mapping: dict[int, int] = {}
    for listen, spec in zip(LISTEN_PORTS, (argv[3], argv[5]), strict=True):
        source, sep, target = spec.partition(":")
        if not sep or source != str(listen) or not PORT.fullmatch(target):
            raise UsageError
        port = int(target)
        if not PORT_MIN <= port <= PORT_MAX:
            raise UsageError
        mapping[listen] = port
    return alias, mapping


def local_ipv4s() -> set[ipaddress.IPv4Address]:
    """The IPv4 addresses of this container's interfaces: `/32 host LOCAL` entries of /proc/net/fib_trie, as
    OPS-SANDBOX FR-SANDBOX-6 (d) reads them."""
    out: set[ipaddress.IPv4Address] = set()
    try:
        with open("/proc/net/fib_trie", encoding="ascii") as f:
            lines = f.read().splitlines()
    except OSError:
        return out
    for prev, line in itertools.pairwise(lines):
        if line.strip() == "/32 host LOCAL" and prev.strip().startswith("|--"):
            try:
                out.add(ipaddress.IPv4Address(prev.strip()[3:].strip()))
            except ValueError:
                continue
    return out


def alias_address(alias: str) -> str:
    """The one IPv4 address the alias resolves to, which must be one of this container's own addresses (the
    alias exists only on the kernel's internal network). Raises OSError otherwise."""
    infos = socket.getaddrinfo(alias, None, socket.AF_INET, socket.SOCK_STREAM)
    found = {ipaddress.IPv4Address(info[4][0]) for info in infos}
    if len(found) != 1:
        raise OSError(f"alias resolves to {len(found)} IPv4 addresses, not 1")
    (address,) = found
    if address not in local_ipv4s():
        raise OSError("alias address is not an address of this container")
    return str(address)


class Listener:
    """One listening port and its fixed destination port."""

    def __init__(self, address: str, port: int, target: int) -> None:
        self.port, self.target = port, target
        self.open = 0
        self.rejected = 0
        self.failed = 0
        self.tasks: set[asyncio.Task[None]] = set()
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind((address, port))
        self.sock.listen(128)
        self.sock.setblocking(False)

    async def accept_loop(self) -> None:
        """Any exception here propagates to main, which exits 1 (fail-stop)."""
        loop = asyncio.get_running_loop()
        while True:
            conn, _ = await loop.sock_accept(self.sock)
            if self.open >= MAX_CONNECTIONS:
                conn.close()
                self.rejected += 1
                log.warning("connection_refused_full port=%d open=%d rejected=%d", self.port, self.open,
                            self.rejected)
                continue
            self.open += 1
            task = asyncio.create_task(self.relay(conn))
            self.tasks.add(task)
            task.add_done_callback(self.tasks.discard)

    async def relay(self, conn: socket.socket) -> None:
        """Copy bytes both ways between the accepted connection and the destination; never raises."""
        writers: list[asyncio.StreamWriter] = []
        try:
            conn.setblocking(False)
            down_r, down_w = await asyncio.open_connection(sock=conn)
            writers.append(down_w)
            try:
                up_r, up_w = await asyncio.wait_for(
                    asyncio.open_connection(DESTINATION, self.target), CONNECT_TIMEOUT_S
                )
            except (OSError, TimeoutError) as error:
                self.failed += 1
                log.warning("upstream_connect_failed port=%d error=%s failed=%d", self.port,
                            type(error).__name__, self.failed)
                return
            writers.append(up_w)
            copies = [asyncio.create_task(_copy(down_r, up_w)), asyncio.create_task(_copy(up_r, down_w))]
            _, pending = await asyncio.wait(copies, return_when=asyncio.FIRST_EXCEPTION)
            for task in pending:
                task.cancel()
        except Exception as error:  # one connection never ends the forwarder
            log.warning("relay_error port=%d error=%s", self.port, type(error).__name__)
        finally:
            try:
                # A transport owns its socket: closing conn under it would drop the buffered tail and free a
                # descriptor number the selector still holds (FR-DEPLOY-19 b).
                for writer in writers:
                    writer.close()
                if not writers:
                    with contextlib.suppress(OSError):
                        conn.close()
                await _closed(writers)
            finally:
                self.open -= 1  # the slot is held until both sockets are closed (FR-DEPLOY-19 c)


async def _closed(writers: list[asyncio.StreamWriter]) -> None:
    """Wait until each closing transport has sent its buffered tail and closed its socket; after
    CLOSE_TIMEOUT_S abort those whose socket is still open (a peer that stopped reading), dropping their tail.
    A transport that closed itself is never aborted: CPython 3.13's selector transport raises on that."""
    waits = asyncio.gather(*(writer.wait_closed() for writer in writers), return_exceptions=True)
    with contextlib.suppress(TimeoutError):
        await asyncio.wait_for(waits, CLOSE_TIMEOUT_S)
    aborted = False
    for writer in writers:
        sock = writer.get_extra_info("socket")
        if sock is not None and sock.fileno() != -1:
            writer.transport.abort()
            aborted = True
    if aborted:
        await asyncio.sleep(0)  # abort schedules the socket's close with call_soon; let it run first


async def _copy(src: asyncio.StreamReader, dst: asyncio.StreamWriter) -> None:
    """Bytes from src to dst until src's end, then a half-close of dst; the payload is never inspected."""
    while data := await src.read(CHUNK):
        dst.write(data)
        await dst.drain()
    if dst.can_write_eof():
        dst.write_eof()


async def serve(alias: str, mapping: dict[int, int]) -> None:
    address = alias_address(alias)
    listeners = [Listener(address, port, target) for port, target in mapping.items()]
    log.info("listening address=%s ports=%s", address,
             ",".join(f"{lst.port}->{lst.target}" for lst in listeners))
    await asyncio.gather(*(lst.accept_loop() for lst in listeners))


def health() -> int:
    """0 when port 8888 accepts on one of this container's IPv4 addresses within 2 s in all, else 1."""
    deadline = time.monotonic() + HEALTH_TIMEOUT_S
    for address in sorted(local_ipv4s()):
        left = deadline - time.monotonic()
        if left <= 0:
            break
        try:
            socket.create_connection((str(address), LISTEN_PORTS[0]), timeout=left).close()
        except OSError:
            continue
        return 0
    return 1


def main(argv: Sequence[str]) -> int:
    logging.basicConfig(stream=sys.stderr, level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        parsed = parse_args(argv)
    except UsageError:
        print(USAGE, file=sys.stderr)
        return 2
    if parsed is None:
        return health()
    try:
        asyncio.run(serve(*parsed))
    except Exception as error:  # fail-stop: a resolution, bind or accept-loop failure
        log.error("forwarder_stopped error=%s", type(error).__name__)
        return 1
    return 1  # the accept loops never end on their own


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
