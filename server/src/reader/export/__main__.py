"""`python -m reader.export import --handle <handle> [--blobs <dir>] <archive>` (SRV-EXPORT FR-EXPORT-13):
restore an archive into an account with no data on this instance, in an api container. The database location
and password are read as `reader-server` reads them; neither is ever printed."""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

from sqlalchemy import text

from reader import blobs
from reader.db import at_heads, make_engine

from .restore import ImportRefused, restore


async def _run(handle: str, blobs_root: Path, archive: Path, environ: Mapping[str, str]) -> dict[str, int]:
    from reader.serve.main import Env, Failure, _target

    try:
        target = _target(Env.read(environ))
    except Failure:
        raise ImportRefused("import_failed") from None
    engine = make_engine(target)
    try:
        if not await at_heads(engine):
            raise ImportRefused("not_migrated")
        async with engine.begin() as conn:
            owner = (
                await conn.execute(
                    text(
                        "SELECT id FROM users WHERE handle = :h AND state = 'active' AND disabled_at IS NULL"
                    ),
                    {"h": handle},
                )
            ).scalar()
            if owner is None:
                raise ImportRefused("user_unknown")
            return await restore(conn, blobs_root, owner, archive)
    finally:
        await engine.dispose()


def main(argv: Sequence[str] | None = None, environ: Mapping[str, str] = os.environ) -> int:
    parser = argparse.ArgumentParser(prog="python -m reader.export")
    commands = parser.add_subparsers(dest="command", required=True)
    command = commands.add_parser("import", help="restore an archive into an account with no data")
    command.add_argument("--handle", required=True)
    command.add_argument("--blobs", type=Path, default=blobs.DEFAULT_ROOT)
    command.add_argument("archive", type=Path)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="%(message)s", stream=sys.stderr)
    logging.getLogger("reader.export").setLevel(logging.INFO)  # FR-EXPORT-14's lines, on stderr
    try:
        restored = asyncio.run(_run(args.handle, args.blobs, args.archive, environ))
    except ImportRefused as refused:
        print(f"import refused {refused.code}", file=sys.stderr)
        return 1
    except Exception:
        print("import refused import_failed", file=sys.stderr)
        return 1
    for key in sorted(restored):
        print(f"{key} {restored[key]} {restored[key]}")
    print("import ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
