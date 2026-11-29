"""Turn Bodhi API objects into Markdown for tool output.

Bodhi user and comment objects carry email addresses. Formatters here only ever
read the ``name`` of a user, so no email can reach tool output.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

MAX_COMMENTS = 5
MAX_COMMENT_CHARS = 300
MAX_NOTES_CHARS = 1000

EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
EMAIL_PLACEHOLDER = "<email hidden>"

STATUS_TEXT = {
    "pending": "pending (not yet pushed to testing)",
    "testing": "testing (in the updates-testing repository)",
    "stable": "stable (pushed to the stable repository)",
    "unpushed": "unpushed (withdrawn by its submitter)",
    "obsolete": "obsolete (replaced by a newer update)",
    "side_tag_active": "side tag active (builds still collecting in a side tag)",
    "side_tag_expired": "side tag expired (the side tag was removed before merging)",
}

REQUEST_TEXT = {
    "testing": "push to testing",
    "stable": "push to stable",
    "obsolete": "mark obsolete",
    "unpush": "unpush",
    "revoke": "revoke the previous request",
}

GATING_TEXT = {
    "waiting": "waiting for test results to arrive",
    "ignored": "not gated: no tests are required for this update",
    "queued": "test runs are queued",
    "running": "tests are running",
    "passed": "all required tests passed",
    "failed": "required tests failed, so the update is blocked",
    "greenwave_failed": "Bodhi could not get a gating decision from Greenwave",
}

COMMENT_BOT = "bodhi"


def redact_emails(text: str) -> str:
    """Replace anything that looks like an email address with a placeholder."""
    return EMAIL_RE.sub(EMAIL_PLACEHOLDER, text)


def _signed(value: Any) -> str:
    return f"{value:+d}" if isinstance(value, int) else str(value)


def _clip(text: str | None, limit: int) -> str:
    text = " ".join((text or "").split())
    if len(text) > limit:
        text = text[: limit - 1].rstrip() + "…"
    return text


def iso_utc(value: str | None) -> str | None:
    """Convert a Bodhi timestamp (``YYYY-MM-DD HH:MM:SS``, UTC, no zone) to ISO 8601.

    Returns ``None`` for missing values and the input unchanged if it cannot be parsed.
    """
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return value
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(UTC).replace(tzinfo=None)
    return parsed.isoformat(timespec="seconds") + "Z"


def describe_status(status: str | None) -> str:
    """Return a plain-English description of an update status."""
    if status is None:
        return "unknown"
    return STATUS_TEXT.get(status, status)


def describe_request(request: str | None) -> str:
    """Return a plain-English description of an update's pending request."""
    if request is None:
        return "none"
    return REQUEST_TEXT.get(request, request)


def describe_gating(status: str | None) -> str:
    """Return a plain-English description of ``test_gating_status``.

    ``None`` means Greenwave gating was not enabled when the update was handled.
    """
    if status is None:
        return "no gating decision (Greenwave gating was not enabled)"
    return GATING_TEXT.get(status, status)


def _karma_line(update: dict[str, Any]) -> str:
    stable = update.get("stable_karma")
    unstable = update.get("unstable_karma")
    parts = [_signed(update.get("karma", 0))]
    if stable is not None:
        auto = "on" if update.get("autokarma") else "off"
        parts.append(f"stable at {_signed(stable)} (autopush {auto})")
    if unstable is not None:
        parts.append(f"unpushed at {_signed(unstable)}")
    return ", ".join(parts)


def _days_line(update: dict[str, Any]) -> str | None:
    days = update.get("stable_days")
    if days is None:
        return None
    auto = "on" if update.get("autotime") else "off"
    return f"{days} days in testing (autopush {auto})"


def _comment_lines(comments: list[dict[str, Any]]) -> list[str]:
    human = [c for c in comments if (c.get("user") or {}).get("name") != COMMENT_BOT]
    newest = sorted(human, key=lambda c: c.get("timestamp") or "", reverse=True)[:MAX_COMMENTS]
    lines = []
    for comment in newest:
        name = (comment.get("user") or {}).get("name", "unknown")
        karma = _signed(comment.get("karma", 0))
        text = _clip(comment.get("text"), MAX_COMMENT_CHARS)
        lines.append(f"- {iso_utc(comment.get('timestamp'))} {name} (karma {karma}): {text}")
    return lines


def format_update(update: dict[str, Any]) -> str:
    """Render a Bodhi update object as Markdown.

    Covers status and request, karma thresholds, gating, dates (ISO 8601 UTC),
    builds and whether they are signed, bugs, critical path groups, the newest
    human comments and the update link. User objects are read by name only and any
    email-like text in notes, bug titles or comments is redacted.
    """
    alias = update.get("alias", "")
    release = update.get("release") or {}
    submitter = (update.get("user") or {}).get("name", "unknown")
    lines = [
        f"# {update.get('title') or alias}",
        "",
        f"- alias: {alias}",
        f"- release: {release.get('long_name') or release.get('name')} ({release.get('name')})",
        f"- submitter: {submitter}",
        f"- status: {describe_status(update.get('status'))}",
        f"- pending request: {describe_request(update.get('request'))}",
        f"- type: {update.get('type')}, severity: {update.get('severity')}",
        f"- karma: {_karma_line(update)}",
    ]
    days = _days_line(update)
    if days:
        lines.append(f"- time to stable: {days}")
    lines.append(f"- gating: {describe_gating(update.get('test_gating_status'))}")
    if update.get("critpath"):
        groups = ", ".join(update.get("critpath_groups") or []) or "unspecified groups"
        lines.append(f"- critical path: yes ({groups})")
    else:
        lines.append("- critical path: no")
    if update.get("from_tag"):
        lines.append(f"- side tag: {update['from_tag']}")

    notes = _clip(update.get("notes"), MAX_NOTES_CHARS)
    if notes:
        lines += ["", "## Notes", "", notes]

    lines += ["", "## Dates (UTC)", ""]
    for field in ("submitted", "testing", "approved", "stable", "modified"):
        value = iso_utc(update.get(f"date_{field}"))
        if value:
            lines.append(f"- {field}: {value}")

    builds = update.get("builds") or []
    lines += ["", "## Builds", ""]
    if builds:
        for build in builds:
            signed = "yes" if build.get("signed") else "no"
            lines.append(f"- {build.get('nvr')} (signed: {signed})")
    else:
        lines.append("- none")

    bugs = update.get("bugs") or []
    lines += ["", "## Bugs", ""]
    if bugs:
        for bug in bugs:
            security = " [security]" if bug.get("security") else ""
            lines.append(f"- rhbz#{bug.get('bug_id')}{security}: {bug.get('title') or ''}".rstrip())
    else:
        lines.append("- none")

    comment_lines = _comment_lines(update.get("comments") or [])
    if comment_lines:
        lines += ["", f"## Newest comments (up to {MAX_COMMENTS}, excluding Bodhi's own)", ""]
        lines += comment_lines

    lines += ["", f"Link: {update.get('url')}"]
    return redact_emails("\n".join(lines))
