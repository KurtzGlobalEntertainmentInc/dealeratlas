# Dealer Atlas Professional 1.0 — App Store submission packet (draft)

Name: Dealer Atlas Professional (25 characters)
Subtitle: Dealership Career Mentor
Primary category: Business; secondary: Education (proposed)
Keywords: automotive,dealership,sales,training,inventory,coaching,vehicle,career,management
Description: Build your dealership skills with practical offline training, knowledge checks, an interactive fictional 3D vehicle walkaround, dealership KPI exercises and a private on-device mentor on supported Apple Intelligence devices. Explore fictional practice inventory or import a limited research snapshot from Dealer Atlas on Mac. Search advertised inventory and dealer records, review source dates and learn responsible automotive research. No account is required. Apple Intelligence depends on supported hardware and settings. Research advertisements are not verified stock or completed transactions. Coaching is educational and can be inaccurate.
Review notes: Open Academy and complete any lesson without accounts or network. Research > Explore fictional demo enables sample inventory; Inventory shows sample rows. In Mentor, select role, topic and mode, enter a fictional question and Get coaching on eligible hardware. Ineligible devices display an explanation and retain Academy access. No reviewer credential required. Do not represent sample data as real.
Privacy draft: no developer collection or tracking in this source version, local imported research and progress only; optional external browser listings; on-device model. Confirm against final binary and actual SDKs. Publish a real public privacy URL and support URL under publisher control, and verify both before submission. In-app local privacy screen provided.
Price: not selected; owner to confirm. Age rating: answer current questionnaire accurately.
Screenshots: capture actual running iPhone and 13-inch iPad app; Academy, module, demo inventory, mentor availability and real model result on eligible hardware. Never fabricate screenshots.
Signing: register provisional bundle ID only after confirming no conflict; select publisher development team, archive, validate, upload to TestFlight, run physical QA, complete App Store Connect metadata, privacy and export compliance, submit for review. No credentials in Git.
Build: cd ios; python3 Scripts/generate_icon.py; xcodegen generate; open DealerAtlas.xcodeproj.
Release blockers: latest build and simulator smoke, real Apple Intelligence generation, data import/removal, VoiceOver and Dynamic Type, 13-inch layout, actual screenshots, public privacy/support URLs, signing and App Store Connect upload. App Store review is not guaranteed.
