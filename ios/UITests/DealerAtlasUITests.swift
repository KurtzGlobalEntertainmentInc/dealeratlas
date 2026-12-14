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
    @MainActor private func capture(_ name: String, _ app: XCUIApplication) {
        let attachment = XCTAttachment(screenshot: app.screenshot())
        attachment.name = name
        attachment.lifetime = .keepAlways
        add(attachment)
    }
}
