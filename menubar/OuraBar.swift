import AppKit
import Foundation

private enum Localization {
    static let language: String = {
        if let raw = ProcessInfo.processInfo.environment["OURA_LANG"],
           !raw.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
            return normalize(raw)
        }
        let path = ("~/.config/oura-copilot/language" as NSString)
            .expandingTildeInPath
        if let raw = try? String(contentsOfFile: path, encoding: .utf8) {
            let value = raw.trimmingCharacters(in: .whitespacesAndNewlines)
            if !value.isEmpty {
                return normalize(value)
            }
        }
        return "en"
    }()

    private static func normalize(_ raw: String) -> String {
        let value = raw.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        return value.hasPrefix("ru") ? "ru" : "en"
    }
}

func L(_ en: String, _ ru: String) -> String {
    Localization.language == "ru" ? ru : en
}

final class AppDelegate: NSObject, NSApplicationDelegate {
    private var statusItem: NSStatusItem!
    private var timer: Timer?
    private var summary: [String: Any]?
    private var lastError: String?
    private var syncing = false

    private static var baseURL: String {
        let value = ProcessInfo.processInfo.environment["OURA_HTTP_URL"]
            ?? "http://127.0.0.1:8787"
        return value.hasSuffix("/") ? String(value.dropLast()) : value
    }

    private static var token: String? {
        if let value = ProcessInfo.processInfo.environment["OURA_HTTP_TOKEN"],
           !value.isEmpty {
            return value
        }
        let path = ("~/.config/oura-copilot/http_token" as NSString)
            .expandingTildeInPath
        guard let raw = try? String(contentsOfFile: path, encoding: .utf8) else {
            return nil
        }
        let value = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        return value.isEmpty ? nil : value
    }

    private let dayItem = NSMenuItem(
        title: L("No data", "Нет данных"),
        action: nil,
        keyEquivalent: ""
    )
    private let errorItem = NSMenuItem(title: "", action: nil, keyEquivalent: "")
    private let readinessItem = NSMenuItem(title: "Readiness —", action: nil, keyEquivalent: "")
    private let sleepItem = NSMenuItem(
        title: L("Sleep —", "Сон —"),
        action: nil,
        keyEquivalent: ""
    )
    private let vitalsItem = NSMenuItem(
        title: L("HRV — · pulse —", "HRV — · пульс —"),
        action: nil,
        keyEquivalent: ""
    )
    private let activityItem = NSMenuItem(
        title: L("Steps — · activity —", "Шаги — · активность —"),
        action: nil,
        keyEquivalent: ""
    )
    private let forecastItem = NSMenuItem(
        title: L("Forecast —", "Прогноз —"),
        action: nil,
        keyEquivalent: ""
    )
    private let coachItem = NSMenuItem(
        title: L("Plan —", "План —"),
        action: nil,
        keyEquivalent: ""
    )
    private let syncItem = NSMenuItem(
        title: L("Sync Oura", "Синхронизировать Oura"),
        action: nil,
        keyEquivalent: "s"
    )

    func applicationDidFinishLaunching(_ notification: Notification) {
        NSApp.setActivationPolicy(.accessory)
        statusItem = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
        statusItem.button?.title = "Oura …"
        buildMenu()
        refresh()
        let timer = Timer.scheduledTimer(withTimeInterval: 300, repeats: true) {
            [weak self] _ in
            self?.refresh()
        }
        RunLoop.main.add(timer, forMode: .common)
        self.timer = timer
    }

    func applicationWillTerminate(_ notification: Notification) {
        timer?.invalidate()
    }

    private func buildMenu() {
        let menu = NSMenu()
        for item in [
            dayItem, errorItem, readinessItem, sleepItem, vitalsItem,
            activityItem, forecastItem, coachItem,
        ] {
            item.isEnabled = false
            menu.addItem(item)
        }
        errorItem.isHidden = true

        menu.addItem(.separator())
        syncItem.target = self
        syncItem.action = #selector(syncOura)
        menu.addItem(syncItem)

        let refreshItem = NSMenuItem(
            title: L("Refresh", "Обновить"),
            action: #selector(refresh),
            keyEquivalent: "r"
        )
        refreshItem.target = self
        menu.addItem(refreshItem)

        let dashboardItem = NSMenuItem(
            title: L("Open Dashboard", "Открыть дашборд"),
            action: #selector(openDashboard),
            keyEquivalent: "d"
        )
        dashboardItem.target = self
        menu.addItem(dashboardItem)

        menu.addItem(.separator())
        let quitItem = NSMenuItem(
            title: L("Quit", "Выйти"),
            action: #selector(quit),
            keyEquivalent: "q"
        )
        quitItem.target = self
        menu.addItem(quitItem)
        statusItem.menu = menu
    }

    @objc private func refresh() {
        guard let token = Self.token else {
            fail(L(
                "Token not found: ~/.config/oura-copilot/http_token",
                "Токен не найден: ~/.config/oura-copilot/http_token"
            ))
            return
        }
        guard let url = URL(string: Self.baseURL + "/api/summary") else {
            fail(L("Invalid OURA_HTTP_URL", "Неверный OURA_HTTP_URL"))
            return
        }
        var request = URLRequest(url: url)
        request.setValue(token, forHTTPHeaderField: "X-Oura-Token")
        request.timeoutInterval = 10
        URLSession.shared.dataTask(with: request) { [weak self] data, response, error in
            DispatchQueue.main.async {
                guard let self = self else { return }
                if let error = error {
                    self.fail(L(
                        "Server unavailable: \(error.localizedDescription)",
                        "Сервер недоступен: \(error.localizedDescription)"
                    ))
                    return
                }
                if let http = response as? HTTPURLResponse, http.statusCode == 401 {
                    self.fail(L("Token rejected (401)", "Токен не принят (401)"))
                    return
                }
                guard let data = data,
                      let object = try? JSONSerialization.jsonObject(with: data),
                      let payload = object as? [String: Any] else {
                    self.fail(L("Invalid server response", "Некорректный ответ сервера"))
                    return
                }
                self.summary = payload
                self.lastError = nil
                self.render()
            }
        }.resume()
    }

    @objc private func syncOura() {
        guard !syncing else { return }
        guard let token = Self.token else {
            fail(L(
                "Token not found: ~/.config/oura-copilot/http_token",
                "Токен не найден: ~/.config/oura-copilot/http_token"
            ))
            return
        }
        guard let url = URL(string: Self.baseURL + "/api/sync") else {
            fail(L("Invalid OURA_HTTP_URL", "Неверный OURA_HTTP_URL"))
            return
        }
        syncing = true
        syncItem.title = L("Syncing…", "Синхронизация…")
        syncItem.isEnabled = false
        var request = URLRequest(url: url)
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.setValue(token, forHTTPHeaderField: "X-Oura-Token")
        request.httpBody = try? JSONSerialization.data(
            withJSONObject: ["days": 7, "include_heart_rate": true]
        )
        request.timeoutInterval = 180
        URLSession.shared.dataTask(with: request) { [weak self] data, response, error in
            DispatchQueue.main.async {
                guard let self = self else { return }
                self.syncing = false
                self.syncItem.title = L("Sync Oura", "Синхронизировать Oura")
                self.syncItem.isEnabled = true
                if let error = error {
                    self.fail(L(
                        "Sync: \(error.localizedDescription)",
                        "Синк: \(error.localizedDescription)"
                    ))
                    return
                }
                if let http = response as? HTTPURLResponse, http.statusCode >= 400 {
                    let body = data.flatMap { String(data: $0, encoding: .utf8) } ?? ""
                    self.fail(L(
                        "Sync: HTTP \(http.statusCode) \(body)",
                        "Синк: HTTP \(http.statusCode) \(body)"
                    ))
                    return
                }
                self.refresh()
            }
        }.resume()
    }

    @objc private func openDashboard() {
        guard let token = Self.token else {
            fail(L(
                "Token not found: ~/.config/oura-copilot/http_token",
                "Токен не найден: ~/.config/oura-copilot/http_token"
            ))
            return
        }
        var components = URLComponents(string: Self.baseURL + "/")
        components?.queryItems = [URLQueryItem(name: "token", value: token)]
        if let url = components?.url {
            NSWorkspace.shared.open(url)
        }
    }

    @objc private func quit() {
        NSApp.terminate(nil)
    }

    private func fail(_ message: String) {
        lastError = message
        render()
    }

    private func render() {
        guard let summary = summary else {
            statusItem.button?.title = "Oura !"
            statusItem.button?.toolTip = lastError
            dayItem.title = L("No connection to cockpit", "Нет связи с кокпитом")
            errorItem.title = "⚠️ \(lastError ?? L("unknown error", "неизвестная ошибка"))"
            errorItem.isHidden = false
            return
        }

        let scores = summary["scores"] as? [String: Any] ?? [:]
        let vitals = summary["vitals"] as? [String: Any] ?? [:]
        let activity = summary["activity"] as? [String: Any] ?? [:]
        let sleep = summary["sleep"] as? [String: Any] ?? [:]
        let forecast = summary["forecast"] as? [String: Any] ?? [:]
        let coach = summary["coach"] as? [String: Any] ?? [:]
        let battery = summary["battery"] as? [String: Any] ?? [:]

        let day = summary["day"] as? String ?? "—"
        let readiness = intValue(scores["readiness"])
        let sleepScore = intValue(scores["sleep"])
        let activityScore = intValue(scores["activity"])
        let hrv = intValue(vitals["hrv"])
        let rhr = intValue(vitals["rhr"])
        let steps = intValue(activity["steps"])
        let sleepHours = doubleValue(sleep["hours"])
        let efficiency = intValue(sleep["efficiency"])
        let forecastSleep = intValue(forecast["sleep_score"])
        let forecastReadiness = intValue(forecast["readiness_score"])
        let training = coach["training"] as? String
        let level = intValue(battery["level"])
        let charging = battery["charging"] as? Bool ?? false
        let batteryDays = doubleValue(battery["days_left"])

        let title = statusTitle(readiness: readiness, sleep: sleepScore, error: lastError != nil)
        statusItem.button?.attributedTitle = title
        statusItem.button?.toolTip = L(
            "Readiness \(text(readiness)) · sleep \(text(sleepScore)) · HRV \(text(hrv)) ms",
            "Readiness \(text(readiness)) · сон \(text(sleepScore)) · HRV \(text(hrv)) мс"
        )

        let dayUnit = L("d", "дн")
        let batteryLabel: String
        if charging {
            batteryLabel = "\(text(level))% ⚡"
        } else if let batteryDays = batteryDays {
            batteryLabel = batteryDays >= 2
                ? "\(text(level))% · ≈\(Int(batteryDays.rounded())) \(dayUnit)"
                : "\(text(level))% · ≈\(String(format: "%.1f", batteryDays)) \(dayUnit)"
        } else {
            batteryLabel = "\(text(level))%"
        }
        dayItem.title = L(
            "\(day) · battery \(batteryLabel)",
            "\(day) · батарея \(batteryLabel)"
        )
        readinessItem.title = L(
            "Readiness \(text(readiness)) · sleep \(text(sleepScore))",
            "Readiness \(text(readiness)) · сон \(text(sleepScore))"
        )
        sleepItem.title = L(
            "Sleep \(hours(sleepHours)) h · efficiency \(text(efficiency))%",
            "Сон \(hours(sleepHours)) ч · эффективность \(text(efficiency))%"
        )
        vitalsItem.title = L(
            "HRV \(text(hrv)) ms · pulse \(text(rhr))",
            "HRV \(text(hrv)) мс · пульс \(text(rhr))"
        )
        activityItem.title = L(
            "Steps \(grouped(steps)) · activity \(text(activityScore))",
            "Шаги \(grouped(steps)) · активность \(text(activityScore))"
        )
        forecastItem.title = L(
            "Forecast: sleep \(text(forecastSleep)) · readiness \(text(forecastReadiness))",
            "Прогноз: сон \(text(forecastSleep)) · readiness \(text(forecastReadiness))"
        )
        coachItem.title = L(
            "Plan: \(training ?? "—")",
            "План: \(training ?? "—")"
        )

        if let lastError = lastError {
            errorItem.title = "⚠️ \(lastError)"
            errorItem.isHidden = false
        } else {
            errorItem.isHidden = true
        }
    }

    private func statusTitle(readiness: Int?, sleep: Int?, error: Bool) -> NSAttributedString {
        let font = NSFont.monospacedDigitSystemFont(ofSize: 12, weight: .medium)
        let result = NSMutableAttributedString()
        if let readiness = readiness {
            let dot = NSMutableAttributedString(
                string: "● ",
                attributes: [.font: NSFont.systemFont(ofSize: 8), .foregroundColor: zoneColor(readiness)]
            )
            result.append(dot)
            result.append(NSAttributedString(
                string: sleep.map { "R\(readiness) S\($0)" } ?? "R\(readiness)",
                attributes: [.font: font, .foregroundColor: NSColor.labelColor]
            ))
        } else {
            result.append(NSAttributedString(
                string: "Oura —",
                attributes: [.font: font, .foregroundColor: NSColor.secondaryLabelColor]
            ))
        }
        if error {
            result.append(NSAttributedString(
                string: " !",
                attributes: [.font: font, .foregroundColor: NSColor.systemOrange]
            ))
        }
        return result
    }

    private func zoneColor(_ readiness: Int) -> NSColor {
        switch readiness {
        case 85...: return .systemGreen
        case 70..<85: return .systemYellow
        default: return .systemRed
        }
    }

    private func text(_ value: Int?) -> String {
        value.map(String.init) ?? "—"
    }

    private func hours(_ value: Double?) -> String {
        value.map { String(format: "%.1f", $0) } ?? "—"
    }

    private func grouped(_ value: Int?) -> String {
        guard let value = value else { return "—" }
        let formatter = NumberFormatter()
        formatter.locale = Locale(identifier: Localization.language == "ru" ? "ru_RU" : "en_US")
        formatter.numberStyle = .decimal
        return formatter.string(from: NSNumber(value: value)) ?? String(value)
    }

    private func intValue(_ value: Any?) -> Int? {
        if let number = value as? NSNumber {
            return number.intValue
        }
        return nil
    }

    private func doubleValue(_ value: Any?) -> Double? {
        if let number = value as? NSNumber {
            return number.doubleValue
        }
        return nil
    }

    static func dump() {
        guard let token = token else {
            print("ERROR: \(L("token not found", "токен не найден"))")
            exit(1)
        }
        guard let url = URL(string: baseURL + "/api/summary") else {
            print("ERROR: \(L("invalid OURA_HTTP_URL", "неверный OURA_HTTP_URL"))")
            exit(1)
        }
        var request = URLRequest(url: url)
        request.setValue(token, forHTTPHeaderField: "X-Oura-Token")
        request.timeoutInterval = 10
        let semaphore = DispatchSemaphore(value: 0)
        var result: Result<[String: Any], Error>?
        URLSession.shared.dataTask(with: request) { data, response, error in
            defer { semaphore.signal() }
            if let error = error {
                result = .failure(error)
                return
            }
            if let http = response as? HTTPURLResponse, http.statusCode == 401 {
                result = .failure(NSError(domain: "OuraBar", code: 401))
                return
            }
            guard let data = data,
                  let object = try? JSONSerialization.jsonObject(with: data),
                  let payload = object as? [String: Any] else {
                result = .failure(NSError(domain: "OuraBar", code: 1))
                return
            }
            result = .success(payload)
        }.resume()
        if semaphore.wait(timeout: .now() + 15) == .timedOut {
            print("ERROR: \(L("timeout", "таймаут"))")
            exit(1)
        }
        switch result {
        case .success(let summary):
            let scores = summary["scores"] as? [String: Any] ?? [:]
            let vitals = summary["vitals"] as? [String: Any] ?? [:]
            let activity = summary["activity"] as? [String: Any] ?? [:]
            let sleep = summary["sleep"] as? [String: Any] ?? [:]
            let forecast = summary["forecast"] as? [String: Any] ?? [:]
            let coach = summary["coach"] as? [String: Any] ?? [:]
            let battery = summary["battery"] as? [String: Any] ?? [:]
            let readiness = scores["readiness"] as? Int
            let sleepScore = scores["sleep"] as? Int
            print("TITLE R\(readiness.map(String.init) ?? "—") S\(sleepScore.map(String.init) ?? "—")")
            print("DAY \(summary["day"] as? String ?? "—")")
            print("READINESS \(readiness ?? -1) SLEEP \(sleepScore ?? -1)")
            print("HRV \(vitals["hrv"] ?? "—") RHR \(vitals["rhr"] ?? "—")")
            print("STEPS \(activity["steps"] ?? "—") ACT \(scores["activity"] ?? "—")")
            print("SLEEP_H \(sleep["hours"] ?? "—") EFF \(sleep["efficiency"] ?? "—")")
            print("FORECAST \(forecast["sleep_score"] ?? "—")/\(forecast["readiness_score"] ?? "—")")
            print("COACH \(coach["training"] ?? "—")")
            print("BATTERY \(battery["level"] ?? "—")")
        case .failure(let error):
            print("ERROR: \(error.localizedDescription)")
            exit(1)
        case nil:
            print("ERROR: \(L("no response", "нет ответа"))")
            exit(1)
        }
    }
}

if ProcessInfo.processInfo.environment["OURABAR_DUMP"] == "1" {
    AppDelegate.dump()
    exit(0)
}

let app = NSApplication.shared
let delegate = AppDelegate()
app.delegate = delegate
app.run()
