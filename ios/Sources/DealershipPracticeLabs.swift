import SwiftUI

struct DealershipMetric: Identifiable {
    let id:String, name:String, numerator:String, denominator:String, note:String
    let percent:Bool
    func calculate(_ a:Double,_ b:Double)->Double? {
        guard a.isFinite,b.isFinite,a>=0,b>0 else { return nil }
        let value=a/b*(percent ? 100:1)
        return value.isFinite ? value:nil
    }
    static let all:[Self]=[
        .init(id:"lead",name:"Lead-to-sale conversion",numerator:"Attributed sales",denominator:"Unique leads",note:"Use the same cohort and time period.",percent:true),
        .init(id:"appointment",name:"Appointment show rate",numerator:"Arrived appointments",denominator:"Scheduled appointments",note:"Count reschedules consistently.",percent:true),
        .init(id:"close",name:"Showroom close rate",numerator:"Retail sales",denominator:"Unique showroom opportunities",note:"Define opportunities consistently.",percent:true),
        .init(id:"gross",name:"Average gross per unit",numerator:"Total recorded gross ($)",denominator:"Units sold",note:"Use approved accounting definitions. This simplified exercise excludes negative gross inputs.",percent:false),
        .init(id:"stock",name:"Monthly inventory turn",numerator:"Units sold this month",denominator:"Average units in stock",note:"A period-specific ratio, not a forecast.",percent:false),
        .init(id:"days",name:"Days of supply",numerator:"Available units",denominator:"Average daily unit sales",note:"Use verified stock, not advertisement counts.",percent:false),
        .init(id:"age",name:"Average inventory age",numerator:"Total days in stock",denominator:"Units measured",note:"Use actual acquisition dates.",percent:false),
        .init(id:"service",name:"Average repair order value",numerator:"Repair order revenue ($)",denominator:"Completed repair orders",note:"Use consistent revenue scope.",percent:false),
        .init(id:"parts",name:"Parts fill rate",numerator:"Requests fulfilled",denominator:"Total parts requests",note:"Define partial fulfillment consistently.",percent:true),
        .init(id:"followup",name:"Follow-up completion",numerator:"Completed approved follow-ups",denominator:"Scheduled approved follow-ups",note:"Honor consent and opt-outs.",percent:true)
    ]
}
struct DealershipMathLab: View {
    @State private var selected=0
    @State private var first=""
    @State private var second=""
    var body:some View {
        let metric=DealershipMetric.all[selected]
        Form {
            Section("Training calculator") {
                Picker("Metric",selection:$selected) { ForEach(DealershipMetric.all.indices,id:\.self) { Text(DealershipMetric.all[$0].name).tag($0) } }
                TextField(metric.numerator,text:$first).keyboardType(.decimalPad).accessibilityIdentifier("kpi.numerator")
                TextField(metric.denominator,text:$second).keyboardType(.decimalPad).accessibilityIdentifier("kpi.denominator")
                if let a=Double(first),let b=Double(second),let result=metric.calculate(a,b) {
                    LabeledContent("Result",value:result.formatted(.number.precision(.fractionLength(0...2)))+(metric.percent ? "%":"")).accessibilityIdentifier("kpi.result")
                } else { Text("Enter nonnegative numbers and a denominator greater than zero.").font(.footnote) }
                Text(metric.note).font(.footnote)
                Button("Clear inputs") { first="";second="" }
            }
            Section { Text("Educational calculations based only on your entries. Not verified dealership performance or financial advice.") }
        }.navigationTitle("Dealership KPIs").onChange(of:selected) { _,_ in first="";second="" }
    }
}
struct TrainingScenario: Identifiable {
    let id:String, title:String, role:String, situation:String, prompt:String, takeaway:String
    static let all:[Self]=[
        .init(id:"s1",title:"A first-time buyer",role:"Sales",situation:"A shopper wants a dependable vehicle but is unsure where to begin.",prompt:"Ask three discovery questions before recommending anything.",takeaway:"Use open questions about transportation needs, priorities and budget."),
        .init(id:"s2",title:"An advertised price dispute",role:"Sales",situation:"A shopper has a competing advertisement with a lower price.",prompt:"Explain how you would compare the offers without making unsupported claims.",takeaway:"Verify equipment, terms, fees and actual availability."),
        .init(id:"s3",title:"A hesitant test drive",role:"Sales",situation:"A customer seems uncertain about driving a larger vehicle.",prompt:"Offer a respectful, low-pressure next step.",takeaway:"Clarify the concern and let the customer decide."),
        .init(id:"s4",title:"Unknown vehicle feature",role:"Sales",situation:"A customer asks about an option you cannot verify.",prompt:"Practice a truthful response.",takeaway:"Explain what you know and check the actual vehicle."),
        .init(id:"s5",title:"The opt-out",role:"Internet sales",situation:"A lead requests no further promotional texts.",prompt:"Describe the next operational action.",takeaway:"Honor the request and document it through approved procedures."),
        .init(id:"s6",title:"Unanswered inquiry",role:"Internet sales",situation:"A shopper requests an availability update, but the inventory status is uncertain.",prompt:"Write a helpful response without promising stock.",takeaway:"Verify status, state uncertainty and agree on a follow-up."),
        .init(id:"s7",title:"An aging unit",role:"Used vehicle management",situation:"A vehicle has been in actual stock for an unusually long period.",prompt:"Identify the information needed before repricing.",takeaway:"Review acquisition cost, condition, confirmed availability and comparable vehicles."),
        .init(id:"s8",title:"Missing advertisement",role:"Used vehicle management",situation:"A competitor listing disappears overnight.",prompt:"Explain what can and cannot be inferred.",takeaway:"Disappearance does not establish a transaction or final sale price."),
        .init(id:"s9",title:"Incoming inventory",role:"New vehicle management",situation:"A buyer asks whether a future allocation will arrive next week.",prompt:"Describe how you would communicate an unconfirmed estimate.",takeaway:"Verify manufacturer status and avoid guarantees."),
        .init(id:"s10",title:"Approval uncertainty",role:"Finance and insurance",situation:"A customer asks whether financing is guaranteed.",prompt:"Respond without promising credit approval.",takeaway:"Refer the decision to authorized review and explain the process accurately."),
        .init(id:"s11",title:"Optional products",role:"Finance and insurance",situation:"A customer is confused about an optional protection product.",prompt:"Explain the next step without applying pressure.",takeaway:"Use verified terms, explain optional status and respect the decision."),
        .init(id:"s12",title:"Coaching a new hire",role:"Sales management",situation:"A new employee repeatedly skips customer discovery.",prompt:"Create a specific coaching exercise and follow-up.",takeaway:"Coach observable behaviors with respectful feedback."),
        .init(id:"s13",title:"Conflicting reports",role:"General management",situation:"Two teams report different monthly sales totals.",prompt:"Propose a reconciliation process.",takeaway:"Verify time periods, definitions, sources and ownership."),
        .init(id:"s14",title:"Additional repair",role:"Service",situation:"A technician identifies additional work during an inspection.",prompt:"Practice explaining findings and obtaining authorization.",takeaway:"Communicate verified findings, expected cost and approved next steps."),
        .init(id:"s15",title:"Parts mismatch",role:"Parts",situation:"The inventory system shows a part that is missing from the shelf.",prompt:"Explain how to resolve the discrepancy.",takeaway:"Verify physical stock, part number and authorized records."),
        .init(id:"s16",title:"Suspicious login request",role:"Dealership IT",situation:"A staff member receives an unexpected request for credentials.",prompt:"Describe the appropriate reporting and verification steps.",takeaway:"Avoid sharing credentials and follow the organization's incident process.")
    ]
}
struct ScenarioLab:View {
    var body:some View {
        List(TrainingScenario.all) { scenario in
            NavigationLink {
                ScenarioPractice(scenario:scenario)
            } label: {
                VStack(alignment:.leading) { Text(scenario.title).font(.headline);Text(scenario.role).font(.caption) }
            }
        }.navigationTitle("Practice Scenarios")
    }
}
struct ScenarioPractice:View {
    let scenario:TrainingScenario
    @State private var response=""
    @State private var revealed=false
    var body:some View {
        Form {
            Section("Fictional workplace situation") { Text(scenario.situation);Text(scenario.prompt).font(.headline) }
            Section("Practice your response") {
                TextEditor(text:$response).frame(minHeight:120).accessibilityLabel("Your fictional practice response")
                Text("Use fictional details only. Responses are not saved.").font(.footnote)
                Button("Review coaching takeaway") { revealed=true }
                    .disabled(response.trimmingCharacters(in:.whitespacesAndNewlines).isEmpty)
                if revealed { Text(scenario.takeaway);Text("Compare the takeaway with your response. This is a self-review, not an AI score.").font(.caption) }
            }
        }.navigationTitle(scenario.title)
    }
}
