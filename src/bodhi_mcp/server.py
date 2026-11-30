"""bodhi-mcp: read-only access to Fedora's Bodhi update system."""

from __future__ import annotations

import json
import re
from typing import Annotated, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field

from bodhi_mcp.client import BodhiClient, BodhiError
from bodhi_mcp.formatting import format_update, update_to_dict

READ_ONLY = ToolAnnotations(
    read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=True
)

ALIAS_RE = re.compile(r"^FEDORA(-[A-Z]+)*-\d{4}-[0-9a-f]{10}$")

INSTRUCTIONS = """\
Read-only access to Fedora's Bodhi update system.
Updates are identified by alias, e.g. FEDORA-2026-1a2b3c4d5e.
Koji build details belong to koji-mcp; Bodhi only knows builds by NVR.
"""


def validate_alias(alias: str) -> str:
    """Return ``alias`` stripped of whitespace, or raise ``ToolError`` if it is malformed.

    Bodhi aliases are a release prefix (``FEDORA``, ``FEDORA-EPEL``, ``FEDORA-FLATPAK``,
    ...), a four-digit year and ten lowercase hex digits, e.g. ``FEDORA-2026-1a2b3c4d5e``.
    Checking this up front gives a clear error and keeps arbitrary paths out of requests.
    """
    alias = alias.strip()
    if not ALIAS_RE.fullmatch(alias):
        raise ToolError(
            f"Invalid update alias {alias!r}. Expected FEDORA-YYYY-xxxxxxxxxx "
            "(ten lowercase hex digits), e.g. FEDORA-2026-1a2b3c4d5e, or an "
            "EPEL/Flatpak alias such as FEDORA-EPEL-2026-1a2b3c4d5e."
        )
    return alias


def create_server(client: BodhiClient) -> MCPServer:
    """Build the MCP server and register its tools against ``client``."""
    mcp = MCPServer("bodhi_mcp", instructions=INSTRUCTIONS)

    @mcp.tool(annotations=READ_ONLY, structured_output=False)
    async def bodhi_get_update(
        alias: Annotated[str, Field(description="Update alias, e.g. 'FEDORA-2026-1a2b3c4d5e'.")],
        response_format: Annotated[
            Literal["markdown", "json"],
            Field(description="'markdown' (default) for reading, 'json' for a trimmed dict."),
        ] = "markdown",
    ) -> str:
        """Get one Bodhi update in full, including whether it can go stable.

        Returns status and pending request, karma against the stable and unstable
        thresholds, gating result in plain English, a stable-readiness verdict with
        reasons (karma or days in testing against the release rules, autopush, gating),
        dates (ISO 8601 UTC), builds with their signed state, bugs, critical path groups,
        the newest comments and the update link. Email addresses are never included.
        """
        alias = validate_alias(alias)
        try:
            data = await client.get(f"/updates/{alias}")
        except BodhiError as exc:
            raise ToolError(f"{exc}. Check that the update alias exists.") from exc
        if response_format == "json":
            return json.dumps(update_to_dict(data["update"]), indent=2)
        return format_update(data["update"])

    return mcp


def main() -> None:
    """Run the server over stdio. Entry point for the ``bodhi-mcp`` command."""
    create_server(BodhiClient()).run("stdio")
