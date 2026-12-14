import XCTest

final class DealerAtlasUITests: XCTestCase {
    @MainActor func testStandaloneDemoAndAcademy() throws {
        let app = XCUIApplication()
        app.launch()
        XCTAssertTrue(app.buttons["Explore fictional demo"].waitForExistence(timeout: 15))
        app.buttons["Explore fictional demo"].tap()
        XCTAssertTrue(app.staticTexts["Fictional practice data — not market evidence"].exists)
        app.tabBars.buttons["Inventory"].tap()
        XCTAssertTrue(app.staticTexts["2025 Example Family SUV"].waitForExistence(timeout: 5))
        capture("01-demo-inventory", app)
        app.tabBars.buttons["Academy"].tap()
        XCTAssertTrue(app.staticTexts["Discover customer needs"].waitForExistence(timeout: 5))
        app.staticTexts["Discover customer needs"].tap()
        XCTAssertTrue(app.buttons["Ask about intended use and priorities"].waitForExistence(timeout: 5))
        app.buttons["Ask about intended use and priorities"].tap()
        XCTAssertTrue(app.staticTexts.containing(NSPredicate(format: "label BEGINSWITH %@", "Correct.")).firstMatch.exists)
        capture("02-knowledge-check", app)
        app.tabBars.buttons["Mentor"].tap()
        XCTAssertTrue(app.staticTexts["On-device Apple Intelligence"].waitForExistence(timeout: 5))
        capture("03-mentor-availability", app)
        app.tabBars.buttons["Research"].tap()
        app.buttons["Exit demo"].tap()
        XCTAssertTrue(app.buttons["Explore fictional demo"].waitForExistence(timeout: 5))
    }
    @MainActor func testWalkaroundAndKPI() throws {
        let app = XCUIApplication()
        app.launch()
        let tab = app.tabBars.buttons["Academy"]
        if tab.waitForExistence(timeout: 3) { tab.tap() }
        else { app.buttons["Academy"].firstMatch.tap() }
        let walkaround = app.descendants(matching: .any)["academy.walkaround"].firstMatch
        XCTAssertTrue(walkaround.waitForExistence(timeout: 10))
        walkaround.tap()
        let rotate = app.buttons["walkaround.rotateLeft"]
        XCTAssertTrue(rotate.waitForExistence(timeout: 10))
        capture("04-vehicle-studio", app)
        rotate.tap()
        app.buttons["walkaround.silver"].tap()
        capture("05-rotated-silver-vehicle", app)
        app.navigationBars.buttons.firstMatch.tap()
        let calculator = app.descendants(matching: .any)["academy.kpi"].firstMatch
        XCTAssertTrue(calculator.waitForExistence(timeout: 5))
        calculator.tap()
        let a = app.textFields["kpi.numerator"]
        let b = app.textFields["kpi.denominator"]
        XCTAssertTrue(a.waitForExistence(timeout: 5))
        a.tap(); a.typeText("25")
        b.tap(); b.typeText("100")
        let result = app.descendants(matching: .any)["kpi.result"].firstMatch
        XCTAssertTrue(result.waitForExistence(timeout: 5))
        XCTAssertTrue(app.staticTexts["25%"].exists || result.label.contains("25%"))
        capture("06-kpi-training", app)
    }
    @MainActor private func capture(_ name: String, _ app: XCUIApplication) {
        let attachment = XCTAttachment(screenshot: app.screenshot())
        attachment.name = name
        attachment.lifetime = .keepAlways
        add(attachment)
    }
}
