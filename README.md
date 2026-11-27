# Dealer Atlas Professional

**Florida Automotive Intelligence Platform — native macOS research workstation**

Dealer Atlas is a locally operated dealership intelligence tool built with Python, SQLite and PySide6. It brings together public dealership information, new/used/certified pre-owned advertisements, employee and dealership-group research, observed pricing changes, market comparisons, and source-quality analysis.

**Research coverage targets all 67 counties in Florida.** Coverage is an ongoing, source-dependent process. The application must not be interpreted as a complete register of active Florida dealerships merely because it has a statewide interface.

## What it does

- **Statewide coverage:** browsable county directory and resumable OpenStreetMap discovery across Florida's 67 counties.
- **License-source research:** separately imports Florida Highway Safety and Motor Vehicles (FLHSMV) motor-vehicle dealer records from an attributed CSV snapshot. VF (franchised) and VI (independent used vehicle) classes are distinct; wholesale, auctions, salvage and service-only facilities are not silently treated as retail automotive dealerships.
- **Dealership profiles:** name, address, phone numbers, group and ownership research where publicly documented; source links, confidence and completeness review.
- **Inventory research:** separate new, used and dealer-described CPO vehicle listings, VIN/stock, asking prices, source URLs, listing timestamps and price observations.
- **Market comparisons:** local database analysis of advertised asking prices; safeguards for repeat VINs, known trim/fuel mismatches and dominant dealerships. **Not a sold-price appraisal.**
- **Public people research:** source-backed staff records, general business inboxes and group leadership evidence, with optional clearly unverified corporate email-pattern hypotheses.
- **Analyst tools:** global search, multi-vehicle comparison, saved inventory filters, local research notes, source review, CSV exports and individual dealership HTML dossiers.
- **Research Center:** opt-in dealer/model watchlists, evidence-based listing and asking-price change events, Florida county briefs, side-by-side dealership intelligence reports, and a manual license-source reconciliation queue.
- **First-run experience:** private local data directory, completely fictional demo mode, and helpful empty-state guidance. No cloud account required.
- **Advanced integrations:** opt-in, token-protected localhost read API, and dealer-authorized inventory CSV ingestion that ignores unrelated personal/customer columns.
- **Operational health:** source freshness, VIN overlaps, suspicious prices, dealership record quality, scan status, manual refresh and scheduled refresh.
- **Private by default:** no user accounts, hosted data service or telemetry. Research files remain on the local machine.

## Minimum requirements

- The legacy source-based macOS launcher advertises macOS 13+, but the new **self-contained Apple Silicon build is tested on macOS 27.2.1**. Compatibility with earlier macOS versions must be validated by building and testing on those versions.
- Python 3.11 or later with pip and venv.
- Internet connectivity for public-source research. No API key is required to view a local research database.

## Installation

Clone the repository:

    git clone https://github.com/KurtzGlobalEntertainmentInc/dealeratlas.git
    cd dealeratlas
    python3 -m venv .venv
    source .venv/bin/activate
    python -m pip install --upgrade pip
    python -m pip install -r requirements.txt
    python studio_pro.py

Create the optional macOS app launcher:

    python build_mac_app.py
    open "$HOME/Applications/Dealer Atlas.app"

The app uses the following data directory by default, to remain compatible with existing installations:

    ~/Documents/CentralFLDealerResearch

You can choose a different, private local directory by setting the environment variable before launching the app:

    export DEALER_ATLAS_DATA_DIR="$HOME/Documents/DealerAtlasData"
    python studio_pro.py

The launcher inherits environment variables from the macOS launch context. If using a custom directory, configure any separately scheduled command-line tasks with the same data directory.

## Statewide Florida dealership discovery

Dealer Atlas contains an explicit 67-county list. Each county is queried separately and progress is recorded locally so completed discovery can be resumed without rerunning everything immediately.

    python florida_discovery.py --folder "$HOME/Documents/CentralFLDealerResearch" --max-counties 67 --delay 12 --recheck-days 14

For a county pilot:

    python florida_discovery.py --folder "$HOME/Documents/CentralFLDealerResearch" --county Alachua --delay 12 --recheck-days 0

This searches public OpenStreetMap car-dealer locations by Florida county boundary. The resilient discovery collector uses documented public Overpass endpoints, tries an alternate provider only for temporary server failures, and stops after HTTP 429 rather than bypassing rate limits. Providers that repeatedly fail or time out enter a bounded per-process cooldown, preventing long repeated timeouts across many counties. A valid 200 response with no named car dealers is **completed empty**; HTTP failure is **source unavailable**. Neither proves there are no actual dealerships in that county. Dealer records are **discovery candidates**, not proof that a business is currently licensed or open.

To retry uncompleted or failed counties while preserving successful results:

    python florida_discovery.py --folder "$HOME/Documents/CentralFLDealerResearch" --failed-only --delay 12

The **Florida Statewide Coverage** workspace displays successfully queried, retry-needed and never-checked counties separately; its Retry Incomplete Counties control launches the same source-aware workflow. It also records the endpoint and HTTP source status so an analyst can inspect failures rather than assuming an empty county.

Use **Export County Audit** to create a dated 67-county CSV report under the private research folder's `reports/` directory. It includes discovery status, last successful query, source endpoint, HTTP code, candidate counts, license-source counts and caveats. **Missing license-source data is blank rather than the misleading number zero.** The GUI likewise displays a dash when VF/VI license totals are not established.

**Dealer identity safety:** distinct OpenStreetMap node/way/relation identifiers are retained, and same-name dealerships in different counties do not automatically merge. Existing verified notes, evidence and business records remain intact; human source review is still required to resolve possible duplicate locations.

### FLHSMV license data

FLHSMV publishes dealership licensing information. Its website or public records access can vary. Dealer Atlas **does not bypass access restrictions**. To import a legally obtained official CSV containing dealer name, county and license type:

    python florida_statewide_cli.py import-csv /path/to/flhsmv-dealers.csv --source-url https://www.flhsmv.gov/motor-vehicles-tags-titles/dealers-installers-manufacturers-distributors-importers/mv-rv-mh-dealer-broker-licenses/list-licensed-dealers/ --source-date 2026-11-26

Replace the date with the actual snapshot publication date. A missing or unknown snapshot date should be left blank. Column aliases for dealership name, county, street address, city, state, ZIP, dealer license number, license type, and license status are supported. View the import audit in the Florida Statewide Coverage workspace.

Data imported from licensing sources are stored in a separate SQLite table with provenance and class information. They are not automatically conflated with the web-crawled dealership records, employees, or inventory.

**License types:** VF = franchise (new-car authority subject to the licensed line-make), VI = independent used-vehicle dealer, VW = wholesale, VA = auction, SD = salvage, SF = service-only. Depending on actual business activity, some license holders may be motorcycle, specialty-vehicle, or other businesses rather than ordinary passenger-vehicle retailers. Review before classification.

### Official resources

- FLHSMV licensed dealer directory: https://www.flhsmv.gov/motor-vehicles-tags-titles/dealers-installers-manufacturers-distributors-importers/mv-rv-mh-dealer-broker-licenses/list-licensed-dealers/
- FLHSMV dealer handbook: https://www.flhsmv.gov/pdf/dealerservices/dealerhandbook.pdf
- Florida Department of State county reference: https://dos.fl.gov/florida-facts/quick-facts/

## Inventory and price research

An inventory listing is **an advertisement observed at a particular time**. Its appearance does not prove availability. Its disappearance does not prove a completed sale. Dealer Atlas separately stores new, used and dealer-described certified inventory when the source makes that distinction.

For public used/CPO inventory or manually requested collection, refer to the Inventory and Operations workspaces. The installed macOS LaunchAgent can refresh at 8:00 AM, 2:00 PM and 8:00 PM local time. Scheduled runs depend on the computer being awake and online. The application also includes a manual refresh command.

Dealer Atlas's price algorithm compares published asking prices and provides a confidence label. Price validation excludes the target dealership from comparison but **is not tested against authoritative sold-price transactions** unless authorized sale records are imported. An authorized transaction CSV importer is included separately and ignores customer personal fields.

## Public contact research

Dealer Atlas collects **publicly displayed professional business contact information** and preserves original source URLs. Email naming patterns inferred from known addresses are **hypotheses**, not verified or deliverable mailboxes. Inferred emails are never included in the verified-email export. Do not use the product for private-account scraping, SMTP probing, circumventing robots rules, or unsolicited messages that violate applicable law.

## Tests

    python -m unittest discover -s . -p 'test_*.py' -q
    python -m py_compile studio_pro.py studio_theme.py studio_search.py florida_statewide.py florida_discovery.py

For headless Qt regression checks on a supported system, set QT_QPA_PLATFORM=offscreen.

## Source code layout

- studio_pro.py — main native PySide6 workstation
- studio_theme.py — cohesive commercial interface styling
- studio_search.py — universal local search
- studio_productivity.py — vehicle comparison and dossier dialogs
- workspace_store.py — private local research notes, favorites and saved filters
- florida_statewide.py / florida_statewide_cli.py — 67-county license-source import and coverage
- florida_discovery.py / osm_sources.py — resumable, rate-limited source-aware county discovery with documented fallback and explicit error classification
- inventory_crawl.py / new_inventory.py — separate publicly advertised inventory feeds
- inventory_store.py / inventory_intelligence.py — local records and VIN observation history
- market_pricing.py / pricing_validation.py — advertised asking-price comparisons and holdout checks
- contact_discovery.py / email_inference.py — public work-contact evidence and explicitly unverified predictions
- database.py / intelligence_store.py — SQLite data stores

## Public repository and data boundaries

**This repository includes only software source and test fixtures.** It does **not** include the developer's actual SQLite databases, scraped employee contact exports, dealership research notes, credentials, log files, local backups, or CSV/HTML reports.

SQLite files, logs, exports, CSV files, key material, environment files and local user folders are intentionally ignored by Git. Before opening an issue or attaching a report publicly, remove any information that should remain private.

Source code is publicly visible. **No open-source license has been granted by default.** Unless a license is added by the copyright holder, all rights are reserved.

Copyright © 2026 Kurtz Global Entertainment Inc.

## Version 4.0 — Research Center and onboarding

This release expands Dealer Atlas to nine integrated workspaces. The Research Center adds a competitor watchlist, source-attributed reports, and manual Florida license matching. The app also has a first-run welcome dialog and a completely fictional demo.

### Explore without real dealer data

    python studio_pro.py --demo

The demo contains three fictional dealerships and 24 synthetic vehicle advertisements with invalid example domains. It is kept in a separate Library/Application Support demo folder. Live crawler and importer controls are disabled there. A custom local data directory is supported:

    python studio_pro.py --data-dir /path/to/private/research

### Competitor watchlists

Create watch rules for dealership, make, model, condition, and optional maximum asking price. Each watchlist records an initial baseline without creating historical false alerts. Later successful inventory collection can record newly observed advertisements and plausible asking-price changes, with original listing URLs and timestamps. **Missing advertisements do not prove a sale.**

Watch rules and activity stay in the private local workspace. An optional macOS LaunchAgent can refresh inventory at 8 AM, 2 PM and 8 PM local time if the user explicitly enables it. Refreshing depends on the computer being awake and the user session running.

### Official Florida licensing review

After a source-attributed FLHSMV license import, the License Review tab suggests possible matches based on dealer name, county, city and street address. Candidates are never automatically promoted to verified. The reviewer must inspect the public evidence and provide a note before accepting or rejecting any match. Historical source records retain their origin and source date.

### Research reports

Generate local, printable HTML documents:

- County intelligence with observed public dealer counts, manufacturer mix, indicative asking-price summaries and license-data caveats.
- Side-by-side comparison of two or three dealerships.
- Watchlist activity reports and a local CSV event export.

Reports are stored in the private reports directory. They exclude inferred emails, private notes and customer transaction records. Open the HTML in a browser and use Print to PDF for a PDF copy.

### Dealer-authorized CSV inventory import

Select a dealership, open the Inventory screen and choose Import Inventory CSV. The feed must include condition (new, used or certified), year, make, model, VIN or stock, asking price and an actual published listing URL. Only approved inventory columns are imported. Customer and unrelated fields are ignored, and bad rows are rejected. Do not import confidential or third-party data without permission.

### Optional loopback-only API

The API does not start automatically. A user can run:

    python local_api.py --folder /path/to/private/research --port 8777

The process prints a random temporary bearer token. Requests must provide it using the HTTP Authorization Bearer header. Available read-only paths:

- GET /v1/health
- GET /v1/dealers?county=Orange&limit=50
- GET /v1/inventory?condition=used&make=Ford&limit=50
- GET /v1/counties
- GET /v1/watch-events

The server binds only to 127.0.0.1 and deliberately excludes private notes, staff emails, credentials, customer records and inferred email addresses.

### Standalone macOS application preview

Install the optional build dependencies, then:

    python -m pip install -r requirements-build.txt
    python build_portable.py

This builds a PyInstaller standalone app, runs the bundled demo and interface self-test, and creates an **unsigned preview DMG** in the ignored release directory.

A Developer ID Application certificate and Apple notarization are required for a frictionless, trusted production Mac distribution. Apple Development certificates are not equivalent. This build has been tested on Apple Silicon macOS 27.2.1; compatibility with earlier macOS versions or Intel Macs has not been established. See docs/DISTRIBUTION.md.

### Limitations

Dealer Atlas does not include a complete independently verified directory of every Florida dealership, an always-on hosted service, authoritative sales-volume data, a public cloud backend or a production update server. The optional API is not a public internet service. No pre-existing data is automatically uploaded to GitHub.
