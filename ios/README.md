# Dealer Atlas — iPhone and iPad mentor preview

Native SwiftUI for iOS/iPadOS 26+, with Apple Foundation Models on eligible devices. No paid AI endpoint, accounts or public backend. The existing desktop program is not replaced.

## Run
On an Xcode 26+ Mac with XcodeGen installed, run:
    cd ios
    python3 Scripts/generate_icon.py
    xcodegen generate
    open DealerAtlas.xcodeproj

Choose the DealerAtlas scheme and an iPhone/iPad simulator. For physical hardware select your authorized development team. The bundle ID is provisional. Apple Intelligence requires eligible hardware, enabled settings, supported region/language and downloaded model; simulator build alone cannot validate generation.

## Research transfer
From the Mac repository root with its normal Python dependencies:
    python export_ios_snapshot.py --output DealerAtlasResearch.json

Transfer the file deliberately through Files/AirDrop and choose Import Mac research. The bounded export contains up to 100 dealer candidates and 100 advertisements per condition (new/used/CPO); not a full directory. No contact emails, private notes, customer records, VINs, credentials or database files are transferred. The Mac read API stays loopback-only. No automatic synchronization or live refresh on iOS. Imported listing text is untrusted; the optional prompt context includes only bounded title, price and observation date. No prompt history is persisted by this app.

## Scope
Research directory, searchable inventory, twelve offline career modules with knowledge checks and saved progress, fictional demo, ten role selections, three on-device coaching modes and availability handling. The initial mentor is a single-turn coach, not a CRM, autonomous pricing tool or legal/credit decision system.

## Release gates
- Compile simulator and unsigned device target on Xcode; correct any failures.
- Validate export with real sanitized data, duplicate and invalid files, accessibility and iPad layouts.
- Test generation and guardrails on actual Apple Intelligence hardware, including model unavailable and malicious listing content.
- Add original app icon, privacy disclosures, verified bundle ID, signing, screenshots, TestFlight and App Store review.
- No claim of App Store deployment or build verification until evidence exists.
