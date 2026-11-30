"""Answer "can this update go stable?" from a Bodhi update object.

The rules follow Bodhi's stable push policy:

- An update in testing can be pushed to stable manually once EITHER its karma reaches
  the release's ``min_karma`` (``critpath_min_karma`` for critical path updates) OR it
  has spent ``mandatory_days_in_testing`` days in testing.
- It is pushed automatically when autokarma is on and karma reaches ``stable_karma``,
  or when autotime is on and it has spent ``stable_days`` days in testing. Any negative
  karma disables the autotime push.
- Failed or unfinished gating tests block the push.
- Releases not composed by Bodhi (Rawhide) only have testing and stable, and updates
  move to stable automatically once gating allows it.

This is a read-only estimate from the data Bodhi returns; Bodhi itself has the final say.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from typing import Any

GATING_BLOCKS = {
    "failed": "required gating tests failed",
    "waiting": "gating is waiting for test results",
    "queued": "gating tests are queued",
    "running": "gating tests are still running",
    "greenwave_failed": "Bodhi could not get a gating decision from Greenwave",
}

CLOSED_STATUS = {
    "obsolete": "it is obsolete (a newer update replaced it)",
    "unpushed": "it was unpushed by its submitter",
    "side_tag_expired": "its side tag expired before it was merged",
}


@dataclass
class Readiness:
    """The outcome of a stable-readiness check.

    ``verdict`` is one of ``already_stable``, ``requested``, ``ready``, ``autopush``,
    ``blocked``, ``not_yet``, ``automatic`` (Rawhide-style) or ``closed``.
    ``can_push_manually`` says whether a packager could request stable right now.
    """

    verdict: str
    summary: str
    can_push_manually: bool
    reasons: list[str] = field(default_factory=list)
    karma: int = 0
    karma_required: int | None = None
    days_in_testing: int | None = None
    days_required: int | None = None

    def as_dict(self) -> dict[str, Any]:
        """Return the readiness as a JSON-serialisable dict."""
        return asdict(self)


def _parse_utc(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def days_in_testing(update: dict[str, Any], now: datetime | None = None) -> int | None:
    """Return whole days since ``date_testing``, or ``None`` if the update never reached testing.

    Bodhi timestamps carry no zone and are UTC.
    """
    start = _parse_utc(update.get("date_testing"))
    if start is None:
        return None
    now = now or datetime.now(UTC)
    return max((now - start).days, 0)


def has_negative_karma(update: dict[str, Any]) -> bool:
    """Return True if any comment on the update gave negative karma."""
    return any((c.get("karma") or 0) < 0 for c in update.get("comments") or [])


def required_karma(update: dict[str, Any]) -> int | None:
    """Return the release's minimum karma for a manual push, honouring critical path."""
    release = update.get("release") or {}
    if update.get("critpath"):
        value = release.get("critpath_min_karma")
        if value is not None:
            return value
    return release.get("min_karma")


def check_stable_readiness(update: dict[str, Any], now: datetime | None = None) -> Readiness:
    """Work out whether ``update`` can go stable, and why or why not.

    ``now`` defaults to the current UTC time and exists so tests are deterministic.
    """
    status = update.get("status")
    request = update.get("request")
    karma = update.get("karma") or 0
    release = update.get("release") or {}
    days = days_in_testing(update, now)
    need_karma = required_karma(update)
    need_days = release.get("mandatory_days_in_testing")
    base = {
        "karma": karma,
        "karma_required": need_karma,
        "days_in_testing": days,
        "days_required": need_days,
    }

    if status == "stable":
        return Readiness("already_stable", "Already stable.", False, **base)
    if status in CLOSED_STATUS:
        return Readiness("closed", f"Cannot go stable: {CLOSED_STATUS[status]}.", False, **base)

    gating = update.get("test_gating_status")
    gating_block = GATING_BLOCKS.get(gating) if gating else None

    if release.get("composed_by_bodhi") is False:
        reasons = [f"{release.get('name') or 'this release'} is not composed by Bodhi"]
        if gating_block:
            reasons.append(gating_block)
            summary = f"Automatic once gating allows it; currently {gating_block}."
        else:
            summary = "Goes stable automatically (Rawhide-style release, no manual push)."
        return Readiness("automatic", summary, False, reasons, **base)

    if status == "side_tag_active":
        return Readiness(
            "not_yet",
            "Not yet: builds are still collecting in an active side tag.",
            False,
            ["the side tag has not been merged into an update in testing"],
            **base,
        )
    if status == "pending":
        return Readiness(
            "not_yet",
            "Not yet: the update has not reached testing.",
            False,
            ["the update is still pending a push to testing"],
            **base,
        )
    if request == "stable":
        return Readiness(
            "requested",
            "Stable push already requested; it goes out with the next compose.",
            False,
            ["request is set to stable"],
            **base,
        )

    reasons: list[str] = []
    karma_ok = need_karma is not None and karma >= need_karma
    days_ok = days is not None and need_days is not None and days >= need_days
    kind = "critical path minimum" if update.get("critpath") else "release minimum"
    if need_karma is not None:
        mark = "met" if karma_ok else "not met"
        reasons.append(f"karma {karma:+d} vs {kind} {need_karma:+d}: {mark}")
    if need_days is not None:
        mark = "met" if days_ok else "not met"
        reasons.append(f"{days or 0} of {need_days} mandatory days in testing: {mark}")

    unstable = update.get("unstable_karma")
    if unstable is not None and karma <= unstable:
        reasons.append(f"karma has reached the unstable threshold {unstable:+d}")
        return Readiness(
            "blocked", "Blocked: karma reached the unstable threshold.", False, reasons, **base
        )

    if gating_block:
        reasons.append(gating_block)
        return Readiness("blocked", f"Blocked: {gating_block}.", False, reasons, **base)

    negative = has_negative_karma(update)
    stable_karma = update.get("stable_karma")
    stable_days = update.get("stable_days")
    auto_by_karma = bool(update.get("autokarma")) and stable_karma is not None
    auto_by_time = bool(update.get("autotime")) and stable_days is not None
    if auto_by_time and negative:
        reasons.append("negative karma disables the autotime push")
        auto_by_time = False

    if auto_by_karma and karma >= stable_karma:
        reasons.append(f"karma reached stable_karma {stable_karma:+d} with autokarma on")
        return Readiness(
            "autopush", "Yes: it will be pushed to stable automatically.", True, reasons, **base
        )
    if auto_by_time and days is not None and days >= stable_days:
        reasons.append(f"{days} days in testing reached stable_days {stable_days} with autotime on")
        return Readiness(
            "autopush", "Yes: it will be pushed to stable automatically.", True, reasons, **base
        )

    if karma_ok or days_ok:
        return Readiness(
            "ready", "Yes: a packager can push it to stable now.", True, reasons, **base
        )

    waits = []
    if need_karma is not None:
        waits.append(f"{need_karma - karma} more karma")
    if need_days is not None:
        waits.append(f"{need_days - (days or 0)} more day(s) in testing")
    summary = "Not yet: needs " + " or ".join(waits) + "." if waits else "Not yet."
    return Readiness("not_yet", summary, False, reasons, **base)
