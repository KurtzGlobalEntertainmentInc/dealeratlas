# Security and privacy — Dealer Atlas Professional

## Data boundaries

Dealer Atlas is local-first. It does not upload research databases or run
analytics telemetry by default. Its public source repository must not contain:

- SQLite databases, private notes, contact exports or collector logs.
- Credentials, tokens, signing certificates, private keys or environment files.
- Dealer-provided customer/CRM/DMS exports or employee personal records.
- Full copies of third-party copyrighted content.

The local data root can be chosen during onboarding or with the application
data-directory argument. Generated reports and watchlist events remain there.
Synthetic demonstration data is isolated in a separately marked location.

## APIs and external websites

The optional API binds to 127.0.0.1, requires a random bearer token per process
run, and exposes only source-backed dealer, public vehicle, county and public
watchlist event fields. Staff emails, private notes, user secrets and inferred
addresses are explicitly excluded from its response schemas. The API is
read-only; cross-origin access is not generally enabled.

The program researches public pages only, respecting robots decisions,
rate-limits, timeouts, and server errors. It does not bypass authentication,
CAPTCHAs, paywalls or access controls.

## Email and evidence labels

Professional emails are confirmed only when directly published in an
appropriate public source. Pattern-inferred email candidates remain separate,
unverified hypotheses. Never treat these as proof of mailbox ownership,
deliverability, consent or permission to send messages.

A discovered dealership is not automatically a franchised dealer. Official
license records remain source-attributed and manual identity reconciliation
requires a reviewer note.

## Responsible disclosure

For security reports, avoid public GitHub issues with exploit details, personal
information or secrets. Use the repository's private vulnerability reporting
feature if the owner enables it, or contact the repository maintainer using
their established official business channels. Do not send private credentials,
customer datasets or downloaded contact databases.

## Release integrity

A public GitHub source repository does not establish that an application binary
is signed, notarized or secure. The current unsigned Apple Silicon technical
preview is not a production Gatekeeper-ready installer. See
docs/DISTRIBUTION.md for the release checklist.
