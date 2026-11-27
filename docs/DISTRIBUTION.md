# Mac distribution checklist — Dealer Atlas Professional

## What is actually produced

The build script creates a standalone Apple Silicon application under the ignored
release/dist folder. It invokes a bundled demo/self-test, then creates a disk
image named DealerAtlasProfessional-4.0.0-arm64-UNSIGNED-PREVIEW.dmg.

It does not copy any live databases or reports into the application bundle.
Local data stays in the user's selected directory. The bundle includes Python,
PySide6 and the application modules; users do not need the developer's .venv.

This artifact is an **unsigned technical preview**. It may be restricted by
macOS Gatekeeper and should not be advertised as notarized, verified by Apple,
or compatible with every Mac.

## Current supported test environment

- Development/build host: Apple Silicon (arm64).
- Build host OS: macOS 27.2.1.
- Python: 3.15.2.
- PyInstaller: 6.22.3.
- Application framework: PySide6.
- Architecture: arm64 only; Intel builds require a separate supported build.

PyInstaller builds on the host and does not automatically prove compatibility
with macOS 13 or other earlier versions. Test a clean supported macOS target
before making minimum-OS claims.

## Reproducible technical build

    python3 -m venv .venv
    source .venv/bin/activate
    python -m pip install -r requirements.txt
    python -m pip install -r requirements-build.txt
    python -m unittest discover -s . -p 'test_*.py' -q
    python build_portable.py

The build script requires the committed DealerAtlas.icns asset. It performs
an offscreen packaged-application smoke test using fictional sample data and
refuses to complete if that test fails.

## Required before production distribution

1. Obtain and install a genuine **Developer ID Application** distribution
   certificate belonging to the authorized software publisher.
2. Audit all packaged dependencies, include attribution/required notices, and
   check third-party licensing.
3. Build the .app with appropriate hardened-runtime settings and sign all
   nested executables, binaries and bundles with the valid Developer ID.
4. Verify the package signature and entitlement configuration.
5. Create the distributor .dmg (or another Apple-supported distribution format).
6. Submit to Apple's notarization service through approved developer tooling.
7. Wait for approval, inspect notarization logs, and staple the ticket.
8. Re-verify Gatekeeper behavior on a **different clean Mac** with no developer
   tools or prior local approvals.
9. Publish signed/notarized files, checksums, platform requirements and release
   notes under a versioned GitHub Release.

A normal Apple Development certificate is **not** a substitute for Developer ID
notarization. Never upload private signing keys, Apple credentials, research
databases, or auth tokens to the public repository or release attachments.

Apple reference: https://developer.apple.com/documentation/security/notarizing-macos-software-before-distribution/

## Behavior of the demo and background collectors

The application does not automatically start live crawling, web telemetry or a
local API during its first-run welcome. Users must opt in to the daily local
schedule. The app supports a demo switch, which uses a separate fictional
workspace and disables live collection controls.

On an installed standalone app, the user may choose Enable Daily Schedule in
Collection Operations. This changes the user's launchd inventory job only after
the confirmation prompt. Any older Dealer Atlas LaunchAgent is backed up.
Scheduled jobs depend on the Mac being on and the user session available.

## Test and provenance of release assets

Keep source-only GitHub Actions tests separate from the macOS binary release
build. For a trustworthy public executable, run Mac build workflows on a
controlled, fresh runner and publish SHA-256 hashes. A successful Linux CI
source test cannot substitute for macOS app signature, installation, or
notarization testing.
