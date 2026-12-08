"""SRV-EXPORT bounds (the spec's `bounds`, pinned by test_params.py) and the archive's format marker.

Callers read them as `params.NAME` at call time, so a test can narrow one."""

from __future__ import annotations

from typing import Final

FORMAT: Final = "reader-ai-export"
VERSION: Final = 1

CHUNK_BYTES = 1048576  # FR-EXPORT-3: one piece of a member
CHUNK_SLACK_BYTES = 262144  # FR-EXPORT-3: what deflate and one local header may add to a chunk
MEMBER_READ_MAX_BYTES = 67108864  # FR-EXPORT-7: a member the import parses
MEMBERS_MAX = 100000  # FR-EXPORT-7: members in one archive
CENTRAL_DIRECTORY_MAX_BYTES = 67108864  # FR-EXPORT-7: the central directory in the end record
MATERIAL_MAX_BYTES = 209715200  # FR-EXPORT-7: a materials/ member (SRV-INGEST's upload cap)
DATA_TOTAL_MAX_BYTES = 8589934592  # FR-EXPORT-7: every member outside materials/
