"""Tests for the "can it go stable?" check and the JSON response format."""

import copy
import json
from datetime import UTC, datetime

import pytest
from conftest import (
    OBSOLETE_ALIAS,
    RAWHIDE_ALIAS,
    STABLE_ALIAS,
    TESTING_ALIAS,
    load_fixture,
)
from mcp.server.mcpserver.exceptions import ToolError

from bodhi_mcp.formatting import format_update, update_to_dict
from bodhi_mcp.readiness import (
    check_stable_readiness,
    days_in_testing,
    has_negative_karma,
    required_karma,
)

# The testing fixture entered testing at 2025-11-21 02:10:13 UTC.
DAY_3 = datetime(2025, 11, 24, 3, 0, tzinfo=UTC)
DAY_8 = datetime(2025, 11, 29, 3, 0, tzinfo=UTC)
DAY_20 = datetime(2025, 12, 11, 3, 0, tzinfo=UTC)


def make_testing_update(**changes):
    """A deep copy of the testing fixture with gating passed and ``changes`` applied."""
    update = copy.deepcopy(load_fixture("update_testing")["update"])
    update["test_gating_status"] = "passed"
    update.update(changes)
    return update


def positive_comments(update):
    for comment in update["comments"]:
        comment["karma"] = max(comment.get("karma") or 0, 0)
    return update


def test_helpers():
    update = make_testing_update()
    assert days_in_testing(update, DAY_8) == 8
    assert days_in_testing({"date_testing": None}) is None
    assert has_negative_karma(update)
    assert required_karma(update) == 2
    assert required_karma({**update, "critpath": False}) == 1


def test_stable_update_is_already_stable():
    result = check_stable_readiness(load_fixture("update_stable")["update"])
    assert result.verdict == "already_stable"
    assert not result.can_push_manually


def test_obsolete_update_is_closed():
    result = check_stable_readiness(load_fixture("update_obsolete")["update"])
    assert result.verdict == "closed"
    assert "obsolete" in result.summary


def test_rawhide_update_is_automatic():
    update = copy.deepcopy(load_fixture("update_rawhide")["update"])
    update["status"] = "testing"
    update["date_stable"] = None
    result = check_stable_readiness(update)
    assert result.verdict == "automatic"
    assert not result.can_push_manually
    assert "not composed by Bodhi" in result.reasons[0]


def test_rawhide_update_waiting_on_gating():
    update = copy.deepcopy(load_fixture("update_rawhide")["update"])
    update.update(status="testing", test_gating_status="running")
    result = check_stable_readiness(update)
    assert result.verdict == "automatic"
    assert "still running" in result.summary


def test_failed_gating_blocks():
    update = make_testing_update(test_gating_status="failed")
    result = check_stable_readiness(update, DAY_8)
    assert result.verdict == "blocked"
    assert "required gating tests failed" in result.summary
    assert not result.can_push_manually


def test_not_enough_karma_or_days():
    result = check_stable_readiness(make_testing_update(karma=1), DAY_3)
    assert result.verdict == "not_yet"
    assert result.summary == "Not yet: needs 1 more karma or 4 more day(s) in testing."
    assert "karma +1 vs critical path minimum +2: not met" in result.reasons
    assert "3 of 7 mandatory days in testing: not met" in result.reasons


def test_enough_days_allows_manual_push():
    result = check_stable_readiness(make_testing_update(karma=1), DAY_8)
    assert result.verdict == "ready"
    assert result.can_push_manually
    assert "8 of 7 mandatory days in testing: met" in result.reasons


def test_enough_karma_allows_manual_push():
    update = make_testing_update(karma=2, critpath=True)
    result = check_stable_readiness(update, DAY_3)
    assert result.verdict == "ready"
    assert result.karma_required == 2


def test_non_critpath_uses_release_min_karma():
    update = make_testing_update(karma=1, critpath=False)
    result = check_stable_readiness(update, DAY_3)
    assert result.verdict == "ready"
    assert "karma +1 vs release minimum +1: met" in result.reasons


def test_autokarma_push():
    result = check_stable_readiness(make_testing_update(karma=3), DAY_3)
    assert result.verdict == "autopush"
    assert "karma reached stable_karma +3 with autokarma on" in result.reasons


def test_autotime_push_without_negative_karma():
    update = positive_comments(make_testing_update(karma=1))
    result = check_stable_readiness(update, DAY_20)
    assert result.verdict == "autopush"
    assert "20 days in testing reached stable_days 14 with autotime on" in result.reasons


def test_negative_karma_disables_autotime():
    result = check_stable_readiness(make_testing_update(karma=1), DAY_20)
    assert result.verdict == "ready"
    assert "negative karma disables the autotime push" in result.reasons


def test_unstable_threshold_blocks():
    result = check_stable_readiness(make_testing_update(karma=-3), DAY_20)
    assert result.verdict == "blocked"
    assert "unstable threshold" in result.summary


@pytest.mark.parametrize(
    ("changes", "verdict"),
    [
        ({"status": "pending", "date_testing": None}, "not_yet"),
        ({"status": "side_tag_active"}, "not_yet"),
        ({"status": "unpushed"}, "closed"),
        ({"status": "side_tag_expired"}, "closed"),
        ({"request": "stable"}, "requested"),
    ],
)
def test_other_states(changes, verdict):
    assert check_stable_readiness(make_testing_update(**changes), DAY_8).verdict == verdict


def test_markdown_includes_readiness():
    text = format_update(make_testing_update(test_gating_status="failed"), DAY_8)
    assert "- can it go stable?: Blocked: required gating tests failed." in text
    assert "## Stable readiness" in text
    assert "- 8 of 7 mandatory days in testing: met" in text


async def call(server, alias, **kwargs):
    result = await server.call_tool("bodhi_get_update", {"alias": alias, **kwargs})
    return "".join(block.text for block in result.content)


async def test_markdown_is_default(server):
    text = await call(server, STABLE_ALIAS)
    assert text.startswith("# ")
    assert "can it go stable?: Already stable." in text


@pytest.mark.parametrize("alias", [STABLE_ALIAS, TESTING_ALIAS, OBSOLETE_ALIAS, RAWHIDE_ALIAS])
async def test_json_format_has_no_emails(server, alias):
    text = await call(server, alias, response_format="json")
    data = json.loads(text)
    assert data["alias"] == alias
    assert "@" not in text
    assert '"email"' not in text


async def test_json_format_contents(server):
    data = json.loads(await call(server, TESTING_ALIAS, response_format="json"))
    assert data["submitter"] == "zbyszek"
    assert data["status"] == "testing"
    assert data["critpath_groups"] == ["critical-path-base", "critical-path-gnome"]
    assert data["builds"] == [{"nvr": "systemd-257.10-1.fc43", "signed": True}]
    assert data["dates"]["submitted"] == "2025-11-20T14:05:21Z"
    assert data["release"]["critpath_min_karma"] == 2
    assert data["stable_readiness"]["verdict"] == "blocked"
    assert all(c["user"] != "bodhi" for c in data["comments"])
    assert data["comments"][0]["user"] == "adamwill"


async def test_invalid_response_format_is_rejected(server):
    with pytest.raises(ToolError, match="response_format"):
        await server.call_tool(
            "bodhi_get_update", {"alias": TESTING_ALIAS, "response_format": "xml"}
        )


def test_json_redacts_free_text_emails():
    update = make_testing_update(notes="mail me at a.b@example.org")
    update["comments"][-1]["text"] = "cc jdoe@redhat.com"
    data = update_to_dict(update, DAY_8)
    assert "@" not in json.dumps(data)
