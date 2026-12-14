import SwiftUI

enum CareerRole: String, CaseIterable, Identifiable {
    case sales = "Sales consultant", internet = "Internet sales", used = "Used vehicle management", new = "New vehicle management", finance = "Finance and insurance", leadership = "Sales management", general = "General management", service = "Service", parts = "Parts", technology = "Dealership IT"
    var id: String { rawValue }
}
enum CoachingMode: String, CaseIterable, Identifiable {
    case coach = "Explain and coach", roleplay = "Practice customer response", feedback = "Evaluate my response"
    var id: String { rawValue }
    var instruction: String {
        switch self {
        case .coach: return "Explain the concept, give three actionable steps and one practice exercise."
        case .roleplay: return "Give one realistic fictional customer statement and ask the learner to reply. Do not invent real dealership facts."
        case .feedback: return "Evaluate the learner's supplied response for accuracy, discovery, respect and next steps. Give specific improvement suggestions, not a certification."
        }
    }
}
extension Snapshot {
    static let demo = Snapshot(schema_version: 1, exported_utc: "Fictional training scenario", dealers: [
        Dealer(id: "demo-d1", name: "Example Harbor Motors (fictional)", city: "Training city", county: nil, brand: nil, public_source: nil, review_status: "Fictional"),
        Dealer(id: "demo-d2", name: "Example Pine Automotive (fictional)", city: "Training city", county: nil, brand: nil, public_source: nil, review_status: "Fictional")
    ], inventory: [
        Vehicle(id: "demo-v1", dealership: "Example Harbor Motors", make: "Example", model: "Family SUV", year: 2025, condition: "used", price: 24000, listing_url: nil, last_seen_utc: "Fictional"),
        Vehicle(id: "demo-v2", dealership: "Example Pine Automotive", make: "Example", model: "Compact Sedan", year: 2024, condition: "used", price: 18500, listing_url: nil, last_seen_utc: "Fictional"),
        Vehicle(id: "demo-v3", dealership: "Example Harbor Motors", make: "Example", model: "Pickup", year: 2026, condition: "new", price: 38000, listing_url: nil, last_seen_utc: "Fictional")
    ])
}
struct PracticeModule: Identifiable {
    let id: String
    let title: String
    let role: String
    let lesson: String
    let question: String
    let choices: [String]
    let correct: Int
    let explanation: String
    static let catalog: [Self] = [
        .init(id:"discovery",title:"Discover customer needs",role:"Sales",lesson:"Start with use case, priorities and budget. Confirm what you heard before presenting a vehicle.",question:"A shopper is unsure about what vehicle to buy. What is your first step?",choices:["Show the most expensive vehicle","Ask about intended use and priorities","Promise a discount"],correct:1,explanation:"Discovery identifies a suitable vehicle without pressure or unsupported promises."),
        .init(id:"presentation",title:"Vehicle presentation",role:"Sales",lesson:"Demonstrate relevant equipment on the actual vehicle. Verify trim and options before claiming they are included.",question:"You are unsure if a safety option is installed. What do you do?",choices:["Verify the equipment first","Assume the trim includes it","Describe it as standard"],correct:0,explanation:"Confirm the equipment rather than inventing a product claim."),
        .init(id:"objection",title:"Handle objections",role:"Sales",lesson:"Acknowledge the concern and compare actual terms and specifications. Never fabricate competitor pricing.",question:"A customer shows a lower advertised price. What next?",choices:["Say the other dealer is dishonest","Invent a lower price","Verify comparable vehicle and terms"],correct:2,explanation:"An evidence-based comparison is more useful than unsupported claims."),
        .init(id:"followup",title:"Professional follow-up",role:"Internet sales",lesson:"Agree on a preferred channel and next contact time. Honor opt-outs and dealership communication policy.",question:"A lead asks you not to text again. What should you do?",choices:["Honor the request","Use another number","Text every day"],correct:0,explanation:"Respect the customer's request and the dealership's compliance process."),
        .init(id:"used",title:"Used inventory review",role:"Used vehicle management",lesson:"Track observed listing dates separately from actual acquisition dates. Confirm availability, cost and condition with authorized records.",question:"An advertisement disappears. What can you conclude?",choices:["It definitely sold","The advertisement is no longer observed","The dealer made a profit"],correct:1,explanation:"An advertisement can disappear for many reasons; it is not proof of sale."),
        .init(id:"new",title:"New vehicle inventory",role:"New vehicle management",lesson:"Review model and trim mix, confirmed incoming units and demand. Distinguish manufacturer guidance from verified current allocation.",question:"How should incoming units be represented?",choices:["As available for delivery now","As guaranteed sales","As incoming, with status verified separately"],correct:2,explanation:"Incoming inventory is not equivalent to on-lot availability."),
        .init(id:"finance",title:"Transparent finance process",role:"Finance and insurance",lesson:"Explain terms and optional products clearly. Refer actual credit decisions to authorized professionals and never promise approval.",question:"A shopper asks whether they are guaranteed approval. What do you say?",choices:["Approval depends on authorized review","Everyone is approved","Approval is automatic today"],correct:0,explanation:"Avoid making promises that cannot be verified."),
        .init(id:"manager",title:"Coach the sales team",role:"Sales management",lesson:"Coach a specific observable behavior, practice it and agree on a follow-up. Avoid discriminatory or humiliating comparisons.",question:"A salesperson rushes discovery. What is the best coaching action?",choices:["Criticize them publicly","Practice open questions and review next interactions","Ignore the behavior"],correct:1,explanation:"A specific behavior and follow-up create actionable coaching."),
        .init(id:"gm",title:"Operational leadership",role:"General management",lesson:"Review verified department metrics, identify bottlenecks and assign ownership. Keep customer and employee information appropriately restricted.",question:"Two reports disagree. What should you do?",choices:["Pick the better number","Publish both as fact","Reconcile source definitions and timestamps"],correct:2,explanation:"Source reconciliation is essential for sound management decisions."),
        .init(id:"service",title:"Service communication",role:"Service",lesson:"Explain the verified concern, diagnosis and proposed work. Obtain appropriate authorization before additional work.",question:"A technician discovers additional work is needed. What next?",choices:["Explain the findings and seek authorization","Perform it without discussion","Promise completion immediately"],correct:0,explanation:"Keep the customer informed and obtain appropriate authorization."),
        .init(id:"parts",title:"Parts inventory",role:"Parts",lesson:"Validate part numbers, fitment and stock status before committing. Record discrepancies and resolve them through approved procedures.",question:"The catalog and shelf count disagree. What should you do?",choices:["Promise the part is available","Reconcile the actual stock","Order without checking"],correct:1,explanation:"Verify stock and fitment before making commitments."),
        .init(id:"it",title:"Dealership technology",role:"IT",lesson:"Use least privilege, approved access, backups and incident reporting. Protect customer data and do not share account credentials.",question:"A staff member asks to use your admin password. What is the right response?",choices:["Share it temporarily","Write it on a note","Use approved individual access provisioning"],correct:2,explanation:"Individual authorized access supports accountability and security.")
    ]
}
struct AcademyView: View {
    @AppStorage("completedModulesV1") private var completed = ""
    private var ids: Set<String> { Set(completed.split(separator: ",").map(String.init)) }
    var body: some View {
        List {
            Section("Your progress") {
                ProgressView(value: Double(ids.intersection(Set(PracticeModule.catalog.map(\.id))).count), total: Double(PracticeModule.catalog.count))
                Text("\(ids.intersection(Set(PracticeModule.catalog.map(\.id))).count) of \(PracticeModule.catalog.count) modules completed")
                Button("Reset learning progress", role: .destructive) { completed = "" }
            }
            Section("Practical training labs") {
                NavigationLink { VehicleWalkaroundLab() } label: { Label("3D vehicle walkaround", systemImage: "car.side") }.accessibilityIdentifier("academy.walkaround")
                NavigationLink { DealershipMathLab() } label: { Label("Dealership KPI calculator", systemImage: "chart.bar.xaxis") }.accessibilityIdentifier("academy.kpi")
                NavigationLink { ScenarioLab() } label: { Label("Customer and management scenarios", systemImage: "person.2") }.accessibilityIdentifier("academy.scenarios")
            }
            Section("Career academy") {
                ForEach(PracticeModule.catalog) { module in
                    NavigationLink {
                        ModuleView(module: module) {
                            completed = ids.union([module.id]).sorted().joined(separator: ",")
                        }
                    } label: {
                        VStack(alignment: .leading, spacing: 4) {
                            Text(module.title).font(.headline)
                            Text(module.role).font(.caption).foregroundStyle(.secondary)
                            if ids.contains(module.id) { Label("Completed", systemImage:"checkmark.circle").font(.caption) }
                        }
                    }
                }
            }
        }.navigationTitle("Dealership Academy")
    }
}
struct ModuleView: View {
    let module: PracticeModule
    let onComplete: () -> Void
    @State private var selected: Int?
    var body: some View {
        Form {
            Section("Learn") { Text(module.lesson) }
            Section("Knowledge check") {
                Text(module.question).font(.headline)
                ForEach(module.choices.indices, id: \.self) { i in
                    Button { selected = i; if i == module.correct { onComplete() } } label: {
                        HStack {
                            Text(module.choices[i])
                            Spacer()
                            if selected == i { Image(systemName:i == module.correct ? "checkmark.circle.fill" : "xmark.circle") }
                        }
                    }.foregroundStyle(.primary)
                }
                if let selected {
                    Text(selected == module.correct ? "Correct. " + module.explanation : "Not quite. Review the lesson and try again.")
                        .accessibilityAddTraits(.updatesFrequently)
                }
            }
        }.navigationTitle(module.title)
    }
}
struct PrivacyView: View {
    var body: some View {
        List {
            Section("Local data") { Text("No account, advertising SDK or developer-operated AI server is used in this version. Research files imported by you and learning progress are stored on your device. Remove imported research in Research and reset progress in Academy.") }
            Section("Apple Intelligence") { Text("The mentor uses Apple's on-device foundation model when available. Responses can be inaccurate. Avoid entering customer names, contact details, credit information or other confidential data. Mentor text is not saved by this app.") }
            Section("External websites") { Text("Opening a source listing in your browser is optional. The destination website has its own privacy practices.") }
            Section("Publisher") { Text("Kurtz Global Entertainment Inc.\nDealer Atlas Professional") }
        }.navigationTitle("Privacy and Data")
    }
}
