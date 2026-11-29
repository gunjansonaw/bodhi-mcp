# Changelog

All notable changes to this project are documented here. The format is based on
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org).

## [Unreleased]

### Added

- Project scaffolding: packaging, CI, contribution guidelines.
- `bodhi_get_update` tool and async Bodhi REST client.
- `bodhi_get_update` validates the alias format before calling Bodhi and returns a
  clear error for malformed aliases.
- `bodhi_get_update` returns the full update: status and pending request in plain
  English, karma against the stable and unstable thresholds, autopush settings, gating
  result, dates as ISO 8601 UTC, builds with their signed state, bugs (security bugs
  marked), critical path groups, side tag, notes, the five newest human comments and the
  update link. Email addresses are never included; email-like text in notes, bug titles
  and comments is redacted.

### Tests

- JSON fixtures shaped like Bodhi API responses (stable, testing, obsolete and Rawhide
  updates) and a shared MockTransport router in `tests/conftest.py`.
