"""Fixtures for the SRV-MCP tests: the SRV-KB tests' Postgres fixtures (re-exported).
This directory has no __init__.py on purpose: a regular package named `mcp` would shadow the MCP
SDK. Helpers live in mcp_support.py.

@trace FR-MCP-1
"""

from __future__ import annotations

from kb.conftest import anyio_backend, pg, pg_container  # noqa: F401 - fixtures re-exported
