import AppKit
import SwiftUI

struct Meter: Decodable {
    let window: String
    let percent: Double
    let reset: String
}

struct Choice: Decodable, Identifiable {
    let id, title: String
    let subtitle, detail, symbol, age, details: String?
    let meters: [Meter]?
    let active: Bool?
}

struct Question: Decodable {
    let title: String
    let hint, selectedID: String?
    let items: [Choice]
    let accounts, refreshing: Bool?
}

func finish(_ id: String = "") -> Never {
    FileHandle.standardOutput.write(try! JSONEncoder().encode(["id": id]))
    exit(0)
}

struct LimitBar: View {
    let meter: Meter
    var color: Color {
        if meter.percent >= 95 { return .red }
        if meter.percent >= 75 { return .orange }
        return .teal
    }
    var body: some View {
        HStack(spacing: 9) {
            Text(meter.window).frame(width: 32, alignment: .trailing)
            ZStack(alignment: .leading) {
                Capsule().fill(Color.secondary.opacity(0.18)).frame(width: 90)
                Capsule().fill(color).frame(width: 0.9 * min(100, max(0, meter.percent)))
            }.frame(height: 8)
            Text(String(format: "%g%%", meter.percent))
                .fontWeight(.semibold).monospacedDigit().frame(width: 51, alignment: .trailing)
            Text(meter.reset).foregroundStyle(.secondary).frame(width: 89, alignment: .trailing)
        }.font(.system(size: 14))
    }
}

struct Reading: Decodable {
    let name: String
    let meters: [Meter]?
    let age, details: String?
    let tokens: Int?
}

struct Panel: View {
    let question: Question
    let choices: [Choice]
    @State private var selected: Int
    @State private var refreshing = false
    @State private var readings: [String: Reading] = [:]
    @State private var hover: String?
    var accounts: Bool { question.accounts == true }
    init(question: Question) {
        self.question = question
        let rows = question.items.filter { question.accounts != true || !["+", "@refresh"].contains($0.id) }
        choices = rows
        _selected = State(initialValue: rows.firstIndex { $0.id == question.selectedID } ?? 0)
    }

    var rowHeight: CGFloat { accounts ? 76 : 68 }
    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            HStack(alignment: .center) {
                VStack(alignment: .leading, spacing: 6) {
                    Text(question.title).font(.system(size: 22, weight: .semibold))
                    if let hint = question.hint {
                        Text(hint).font(.system(size: 15)).foregroundStyle(.secondary)
                    }
                }
                Spacer()
                if accounts {
                    Button { refresh(force: true) } label: {
                        Label(refreshing ? "Refreshing…" : "Refresh usage", systemImage: "arrow.clockwise")
                    }.controlSize(.large).disabled(refreshing).keyboardShortcut("r", modifiers: [.command])
                }
            }.padding(.horizontal, 22).padding(.top, 19).padding(.bottom, 15)
            if accounts {
                HStack {
                    Text("ACCOUNT")
                    Spacer()
                    Text("LIMIT USED")
                    Text("RESETS").frame(width: 95, alignment: .trailing)
                }
                .font(.system(size: 12, weight: .semibold)).foregroundStyle(.secondary)
                .padding(.horizontal, 30).padding(.bottom, 8)
            }
            ScrollViewReader { reader in
                ScrollView {
                    VStack(spacing: 4) {
                        ForEach(Array(choices.enumerated()), id: \.element.id) { index, item in
                            row(item, index).id(index)
                        }
                    }.padding(.horizontal, 12).padding(.vertical, 3)
                }
                .onAppear { reader.scrollTo(selected, anchor: .center) }
                .onChange(of: selected) { _, value in reader.scrollTo(value, anchor: .center) }
            }.frame(height: min(CGFloat(choices.count) * (rowHeight + 4) + 6, 445))
            Divider().padding(.top, 9)
            HStack(spacing: 14) {
                if accounts {
                    Button { finish("+") } label: { Label("Add account", systemImage: "plus") }
                } else {
                    Button("Back") { finish("back") }
                }
                Spacer()
                Text("↑ ↓  Navigate     ↩  Choose     Esc  Close").font(.system(size: 13)).foregroundStyle(.secondary)
            }.padding(.vertical, 12).padding(.horizontal, 22).controlSize(.regular)
        }.frame(width: 712).background(Color(nsColor: .windowBackgroundColor))
        .onAppear {
            if question.refreshing == true { refresh(force: false) }
            NSEvent.addLocalMonitorForEvents(matching: .keyDown) { event in
                switch event.keyCode {
                case 53: finish()
                case 125: selected = (selected + 1) % choices.count
                case 126: selected = (selected + choices.count - 1) % choices.count
                case 36, 76: finish(choices[selected].id)
                case 123 where !accounts: finish("back")
                default: return event
                }
                hover = nil
                return nil
            }
        }
    }

    func refresh(force: Bool) {
        refreshing = true
        DispatchQueue.global(qos: .userInitiated).async {
            let process = Process()
            let pipe = Pipe()
            process.executableURL = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent(".local/bin/claude-switch")
            process.arguments = force ? ["_meters", "force"] : ["_meters"]
            process.standardOutput = pipe
            process.standardInput = FileHandle.nullDevice
            process.standardError = FileHandle.nullDevice
            let results: [Reading]
            do {
                try process.run()
                let data = pipe.fileHandleForReading.readDataToEndOfFile()
                results = try JSONDecoder().decode([Reading].self, from: data)
            } catch {
                results = []
            }
            DispatchQueue.main.async {
                readings = Dictionary(uniqueKeysWithValues: results.map { ($0.name, $0) })
                refreshing = false
            }
        }
    }

    func row(_ item: Choice, _ index: Int) -> some View {
        let reading = readings[item.id]
        let bars = reading.map { $0.meters ?? [] } ?? item.meters ?? []
        let active = item.active == true
        let highlighted = index == selected
        let background = hover == item.id ? Color.secondary.opacity(0.12) : Color(nsColor: .controlBackgroundColor)
        return Button { finish(item.id) } label: {
            HStack(spacing: 13) {
                Image(systemName: active ? "checkmark.circle.fill" : item.symbol ?? "circle")
                    .font(.system(size: 21)).foregroundColor(active ? .accentColor : .secondary).frame(width: 24)
                VStack(alignment: .leading, spacing: 5) {
                    Text(item.title).font(.system(size: 17, weight: .semibold)).lineLimit(1)
                    if let subtitle = item.subtitle {
                        let age = reading?.age ?? item.age
                        Text(subtitle + (age.map { "  ·  " + $0 } ?? "")).font(.system(size: 14)).foregroundStyle(.secondary).lineLimit(2)
                    }
                }
                Spacer(minLength: 4)
                if !bars.isEmpty {
                    VStack(alignment: .trailing, spacing: 5) {
                        ForEach(bars.indices, id: \.self) { LimitBar(meter: bars[$0]) }
                    }.fixedSize()
                } else if let detail = item.detail {
                    Text(reading != nil ? "Check /usage" : detail).font(.system(size: 15, weight: .medium)).foregroundStyle(.secondary).lineLimit(2)
                }
            }.padding(.horizontal, 16).frame(height: rowHeight)
             .background(RoundedRectangle(cornerRadius: 12).fill(highlighted ? Color.accentColor.opacity(0.12) : background))
             .overlay(RoundedRectangle(cornerRadius: 12).stroke(highlighted ? Color.accentColor.opacity(0.7) : Color.secondary.opacity(0.09)))
             .contentShape(Rectangle())
        }.buttonStyle(.plain).onHover { inside in
            if inside { hover = item.id } else if hover == item.id { hover = nil }
        }.help([item.title, item.subtitle, reading?.details ?? item.details ?? item.detail].compactMap { $0 }.joined(separator: " · "))
    }
}

final class CloseHandler: NSObject, NSWindowDelegate {
    func windowWillClose(_ notification: Notification) { finish() }
}

let input = FileHandle.standardInput.readDataToEndOfFile()
let question = try JSONDecoder().decode(Question.self, from: input)
guard !question.items.isEmpty else { finish() }
let app = NSApplication.shared
app.setActivationPolicy(.accessory)
let window = NSWindow(contentRect: .zero, styleMask: [.titled, .closable, .fullSizeContentView],
                      backing: .buffered, defer: false)
let handler = CloseHandler()
window.delegate = handler
window.titlebarAppearsTransparent = true
window.titleVisibility = .hidden
window.isMovableByWindowBackground = true
window.level = .floating
window.collectionBehavior = [.moveToActiveSpace, .fullScreenAuxiliary]
let panel = Panel(question: question)
guard !panel.choices.isEmpty else { finish() }
let host = NSHostingView(rootView: panel)
window.contentView = host
window.setContentSize(host.fittingSize)
window.center()
window.makeKeyAndOrderFront(nil)
app.activate(ignoringOtherApps: true)
app.run()
