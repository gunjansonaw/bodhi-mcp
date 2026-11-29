"""Tests for the full Markdown output of bodhi_get_update."""

import copy

import pytest
from conftest import (
    OBSOLETE_ALIAS,
    RAWHIDE_ALIAS,
    STABLE_ALIAS,
    TESTING_ALIAS,
    load_fixture,
)

from bodhi_mcp.formatting import (
    EMAIL_PLACEHOLDER,
    MAX_COMMENTS,
    describe_gating,
    describe_request,
    describe_status,
    format_update,
    iso_utc,
    redact_emails,
)

ALL_ALIASES = [STABLE_ALIAS, TESTING_ALIAS, OBSOLETE_ALIAS, RAWHIDE_ALIAS]
FIXTURE_NAMES = ["update_stable", "update_testing", "update_obsolete", "update_rawhide"]


async def call(server, alias: str) -> str:
    result = await server.call_tool("bodhi_get_update", {"alias": alias})
    return "".join(block.text for block in result.content)


@pytest.mark.parametrize("alias", ALL_ALIASES)
async def test_output_never_contains_an_email(server, alias):
    text = await call(server, alias)
    assert "@" not in text


@pytest.mark.parametrize("name", FIXTURE_NAMES)
def test_fixture_emails_do_not_leak(name):
    update = load_fixture(name)["update"]
    text = format_update(update)
    emails = [update["user"]["email"]] + [c["user"]["email"] for c in update["comments"]]
    for email in emails:
        assert email not in text


async def test_testing_update_details(server):
    text = await call(server, TESTING_ALIAS)
    assert "status: testing (in the updates-testing repository)" in text
    assert "pending request: none" in text
    assert "karma: +1, stable at +3 (autopush on), unpushed at -3" in text
    assert "14 days in testing (autopush on)" in text
    assert "gating: required tests failed, so the update is blocked" in text
    assert "critical path: yes (critical-path-base, critical-path-gnome)" in text
    assert "submitter: zbyszek" in text
    assert "systemd-257.10-1.fc43 (signed: yes)" in text
    assert "rhbz#2412001: systemd-resolved crashes" in text
    assert "submitted: 2025-11-20T14:05:21Z" in text
    assert "frantisekz (karma -1): Bond interface" in text
    assert f"Link: https://bodhi.fedoraproject.org/updates/{TESTING_ALIAS}" in text


async def test_bodhi_bot_comments_are_skipped_and_newest_come_first(server):
    text = await call(server, TESTING_ALIAS)
    assert "has been pushed to testing" not in text
    assert text.index("adamwill") < text.index("frantisekz") < text.index("geraldosimiao")


async def test_security_bug_is_marked(server):
    text = await call(server, STABLE_ALIAS)
    assert "[security]: CVE-2025-6075" in text
    assert "status: stable (pushed to the stable repository)" in text


async def test_obsolete_and_rawhide(server):
    obsolete = await call(server, OBSOLETE_ALIAS)
    assert "obsolete (replaced by a newer update)" in obsolete
    assert "critical path: no" in obsolete
    rawhide = await call(server, RAWHIDE_ALIAS)
    assert "not gated: no tests are required" in rawhide
    assert "Bugs\n\n- none" in rawhide


def test_unsigned_build_and_pending_request():
    update = copy.deepcopy(load_fixture("update_testing")["update"])
    update["builds"][0]["signed"] = False
    update["request"] = "stable"
    text = format_update(update)
    assert "systemd-257.10-1.fc43 (signed: no)" in text
    assert "pending request: push to stable" in text


def test_side_tag_update():
    update = copy.deepcopy(load_fixture("update_testing")["update"])
    update["status"] = "side_tag_active"
    update["from_tag"] = "f43-build-side-12345"
    text = format_update(update)
    assert "side tag active" in text
    assert "side tag: f43-build-side-12345" in text


def test_comments_are_capped_and_clipped():
    update = copy.deepcopy(load_fixture("update_testing")["update"])
    template = update["comments"][-1]
    update["comments"] = [
        {**template, "timestamp": f"2025-11-25 10:00:{i:02d}", "text": f"c{i} " + "x" * 400}
        for i in range(MAX_COMMENTS + 3)
    ]
    text = format_update(update)
    assert text.count("adamwill (karma") == MAX_COMMENTS
    assert "c7 " in text
    assert "c0 " not in text
    assert "x" * 400 not in text


def test_email_in_free_text_is_redacted():
    update = copy.deepcopy(load_fixture("update_testing")["update"])
    update["notes"] = "Ping me at someone.else+bodhi@example.org if it breaks."
    update["comments"][-1]["text"] = "Reported by jdoe@redhat.com upstream."
    update["bugs"][0]["title"] = "crash reported by a.b@c.example.com"
    text = format_update(update)
    assert "@" not in text
    assert text.count(EMAIL_PLACEHOLDER) == 3


def test_minimal_update_does_not_crash():
    text = format_update({"alias": TESTING_ALIAS})
    assert TESTING_ALIAS in text
    assert "no gating decision" in text
    assert "Builds\n\n- none" in text


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("2025-11-20 14:05:21", "2025-11-20T14:05:21Z"),
        ("2025-11-20T14:05:21+02:00", "2025-11-20T12:05:21Z"),
        (None, None),
        ("", None),
        ("not a date", "not a date"),
    ],
)
def test_iso_utc(value, expected):
    assert iso_utc(value) == expected


def test_describers_fall_back_to_raw_values():
    assert describe_status("brand_new") == "brand_new"
    assert describe_request(None) == "none"
    assert describe_gating(None).startswith("no gating decision")
    assert describe_gating("queued") == "test runs are queued"


def test_redact_emails_leaves_urls_alone():
    url = "https://bodhi.fedoraproject.org/updates/FEDORA-2025-b3e90a1c55"
    assert redact_emails(url) == url
