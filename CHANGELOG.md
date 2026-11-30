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
- `bodhi_get_update` answers "can it go stable?": a verdict with reasons based on karma
  against the release minimum (critical path minimum for critpath updates), days in
  testing against the mandatory period, autokarma and autotime (negative karma disables
  autotime), the unstable threshold and gating. Rawhide-style releases are reported as
  going stable automatically.
- `bodhi_get_update` takes `response_format`: `markdown` (default) or `json`, a trimmed
  dict with users by name only and email-like text redacted.

### Tests

- JSON fixtures shaped like Bodhi API responses (stable, testing, obsolete and Rawhide
  updates) and a shared MockTransport router in `tests/conftest.py`.
