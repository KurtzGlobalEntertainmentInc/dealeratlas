# Dealer Atlas Professional — 4.0 release notes

## 4.0.0 — Research workstation foundation

This version adds:
- A ninth integrated Research Center workspace.
- Opt-in dealership/vehicle watchlists with initial baseline and observed asking-price changes.
- A human-reviewed FLHSMV VF/VI license reconciliation queue, with original source and reviewer notes.
- County market briefs, side-by-side dealership reports, watch activity reports and CSV exports.
- Local-only research report history and improved empty states.
- Dealer-authorized inventory CSV imports with limited, whitelisted vehicle fields.
- A token-protected, read-only, localhost API. No server automatically starts.
- A first-run welcome and an isolated synthetic demo with no live collection.
- An explicit opt-in macOS daily refresh schedule with backup and rollback protection.
- A standalone Apple Silicon macOS app and **unsigned** DMG preview build script.
- Additional synthetic regression coverage and clean-install GUI tests.

### What has been tested

The source regression suite, empty workspace, synthetic demo, and real private
workspace are exercised by automated/headless tests on the development machine.
The PyInstaller macOS executable is checked with the same demo self-test. This
does not establish real-time statewide data completeness or validate all third-party
dealer websites.

### Data trust

A public ad is not a confirmed sale or stock count. Missing listing URLs do not
prove stock has sold. Predicted email conventions are not verified mailboxes.
Dealer-license imports remain source-attributed and require human review.
The official statewide VF/VI licensing dataset is not bundled.

### Distribution status

The standalone artifact is built on Apple Silicon macOS 27.2.1. It has no
Developer ID production signature or Apple notarization at this stage, and is
not represented as frictionless Gatekeeper-ready distribution. Production
release should follow the signing/notarization checklist in docs/DISTRIBUTION.md.
