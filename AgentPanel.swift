import AppKit
import SwiftUI

struct Meter: Decodable {
    let window: String
    let percent: Double
    let reset: String
}

struct Choice: Decodable, Identifiable {
    let id, title: String
    let subtitle, detail, symbol, age, details, provider: String?
    let meters: [Meter]?
    let active: Bool?
}

struct Question: Decodable {
    let title: String
    let hint, selectedID, draft: String?
    let items: [Choice]
    let accounts, refreshing, review: Bool?
    let confirm: String?
}

func finish(_ id: String = "") -> Never {
    FileHandle.standardOutput.write(try! JSONEncoder().encode(["id": id]))
    exit(0)
}

struct LimitBar: View {
    static let resetWidth: CGFloat = 140
    private let barWidth: CGFloat = 72
    let meter: Meter
    var color: Color {
        if meter.percent >= 95 { return .red }
        if meter.percent >= 75 { return .orange }
        return .teal
    }
    var body: some View {
        HStack(spacing: 9) {
            Text(meter.window).frame(minWidth: 18, alignment: .trailing)
            ZStack(alignment: .leading) {
                Capsule().fill(Color.secondary.opacity(0.18)).frame(width: barWidth)
                Capsule().fill(color).frame(width: barWidth * min(100, max(0, meter.percent)) / 100)
            }.frame(height: 6)
            Text(meter.percent.formatted(.number.precision(.fractionLength(0...1))) + "%")
                .fontWeight(.semibold).monospacedDigit().lineLimit(1).minimumScaleFactor(0.85)
                .frame(width: 46, alignment: .trailing)
            Text(meter.reset).foregroundStyle(.secondary).monospacedDigit()
                .lineLimit(1).minimumScaleFactor(0.9).frame(width: Self.resetWidth, alignment: .trailing)
        }.font(.system(size: 13))
    }
}

struct Reading: Decodable {
    let name: String
    let meters: [Meter]?
    let age, details: String?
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

    var rowHeight: CGFloat { accounts ? 67 : 60 }

    var body: some View {
        VStack(spacing: 0) {
            HStack(spacing: 10) {
                if accounts {
                    Text(question.title).font(.system(size: 19, weight: .semibold))
                    Spacer()
                    Button { refresh(force: true) } label: {
                        Label(refreshing ? "Refreshing…" : "Refresh", systemImage: "arrow.clockwise")
                            .font(.system(size: 13, weight: .medium)).foregroundStyle(.secondary)
                    }
                    .buttonStyle(.plain).disabled(refreshing).keyboardShortcut("r", modifiers: [.command])
                    .help("Refresh account usage")
                } else {
                    Button { finish("back") } label: {
                        Image(systemName: "chevron.left").font(.system(size: 14, weight: .semibold))
                            .frame(width: 26, height: 26).background(.quaternary, in: Circle())
                    }.buttonStyle(.plain).help("Back")
                    Text(question.title).font(.system(size: 18, weight: .semibold)).lineLimit(2)
                    Spacer()
                    if let hint = question.hint {
                        Text(hint).font(.system(size: 12)).foregroundStyle(.secondary)
                    }
                }
            }.padding(.horizontal, 22).padding(.top, 18).padding(.bottom, 12)
            if accounts {
                HStack {
                    Text("ACCOUNT")
                    Spacer()
                    Text("LIMIT USED")
                    Text("RESETS").frame(width: LimitBar.resetWidth + 5, alignment: .trailing)
                }
                .font(.system(size: 10.5, weight: .semibold)).tracking(0.7).foregroundStyle(.secondary)
                .padding(.horizontal, 23).padding(.bottom, 4)
            }
            ScrollViewReader { reader in
                ScrollView {
                    LazyVStack(spacing: 2) {
                        ForEach(Array(choices.enumerated()), id: \.element.id) { index, item in
                            row(item, index).id(index)
                        }
                    }.padding(.horizontal, 10).padding(.vertical, 2)
                }
                .onAppear { reader.scrollTo(selected, anchor: .center) }
                .onChange(of: selected) { _, value in reader.scrollTo(value, anchor: .center) }
            }.frame(height: min(CGFloat(choices.count) * (rowHeight + 2) + 4, 390))
            Divider().padding(.top, 7)
            HStack(spacing: 14) {
                if accounts {
                    Button { finish("+") } label: {
                        Label("Add account", systemImage: "plus.circle").font(.system(size: 13, weight: .medium))
                    }.buttonStyle(.plain).foregroundStyle(Color.accentColor)
                }
                Spacer()
                keyHint("↑ ↓", "Navigate")
                keyHint("↩", accounts ? "See options" : "Choose")
                keyHint("esc", "Close")
            }.padding(.vertical, 11).padding(.horizontal, 21)
        }.frame(width: 656).background(Color(nsColor: .windowBackgroundColor))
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

    func keyHint(_ key: String, _ text: String) -> some View {
        HStack(spacing: 5) {
            Text(key).font(.system(size: 11, weight: .medium)).padding(.horizontal, 5).frame(height: 18)
                .background(.quaternary, in: RoundedRectangle(cornerRadius: 4))
            Text(text).font(.system(size: 12))
        }.foregroundStyle(.secondary)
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
        let highlighted = index == selected
        let tint: Color
        let icon: String
        switch item.provider {
        case "claude": (tint, icon) = (.orange, "sun.max.fill")
        case "codex": (tint, icon) = (.teal, "terminal")
        default: (tint, icon) = (.accentColor, item.symbol ?? "arrow.right")
        }
        let fill = highlighted ? Color.accentColor.opacity(0.11) : (hover == item.id ? Color.secondary.opacity(0.09) : .clear)
        return Button { finish(item.id) } label: {
            HStack(spacing: 9) {
                Image(systemName: icon).font(.system(size: 17, weight: .medium))
                    .foregroundStyle(tint).frame(width: 33, height: 33)
                    .background(tint.opacity(0.12), in: RoundedRectangle(cornerRadius: 10, style: .continuous))
                VStack(alignment: .leading, spacing: 4) {
                    HStack(spacing: 6) {
                        Text(item.title).font(.system(size: 15, weight: .semibold)).lineLimit(1)
                        if item.active == true {
                            Image(systemName: "checkmark.circle.fill").foregroundStyle(Color.accentColor)
                                .font(.system(size: 14)).accessibilityLabel("Active here")
                        }
                    }
                    if let subtitle = item.subtitle {
                        let age = reading?.age ?? item.age
                        Text(subtitle + (age.map { "  ·  " + $0 } ?? ""))
                            .font(.system(size: 13)).foregroundStyle(.secondary).lineLimit(2)
                            .allowsTightening(true).minimumScaleFactor(0.9)
                    }
                }
                Spacer(minLength: 2)
                if !bars.isEmpty {
                    VStack(alignment: .trailing, spacing: 5) {
                        ForEach(bars.indices, id: \.self) { LimitBar(meter: bars[$0]) }
                    }.fixedSize()
                } else if accounts && item.provider != nil {
                    Text(refreshing ? "Checking usage…" : "No reading yet")
                        .font(.system(size: 13)).foregroundStyle(.secondary)
                } else if let detail = item.detail {
                    Text(detail)
                        .font(.system(size: 13, weight: .medium)).foregroundStyle(.secondary).lineLimit(2)
                }
                if !accounts && !item.id.hasPrefix("row") {
                    Image(systemName: "chevron.right").font(.system(size: 11, weight: .semibold)).foregroundStyle(.tertiary)
                }
            }.padding(.horizontal, 13).frame(height: rowHeight)
             .background(fill, in: RoundedRectangle(cornerRadius: 11, style: .continuous))
             .overlay(RoundedRectangle(cornerRadius: 11, style: .continuous)
                .strokeBorder(highlighted ? Color.accentColor.opacity(0.45) : .clear))
             .contentShape(Rectangle())
        }.buttonStyle(.plain).onHover { inside in
            if inside { hover = item.id } else if hover == item.id { hover = nil }
        }.help([item.title, item.subtitle, reading?.details ?? item.details ?? item.detail].compactMap { $0 }.joined(separator: " · "))
    }
}

struct SwitchReview: View {
    let question: Question

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack(spacing: 10) {
                Button { finish("back") } label: {
                    Image(systemName: "chevron.left").font(.system(size: 14, weight: .semibold))
                        .frame(width: 26, height: 26).background(.quaternary, in: Circle())
                }.buttonStyle(.plain).help("Back to choices")
                Text(question.title).font(.system(size: 18, weight: .semibold))
            }
            if let hint = question.hint {
                Text(hint).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            }
            ScrollView {
                VStack(alignment: .leading, spacing: 0) {
                    ForEach(question.items) { item in
                        HStack(spacing: 10) {
                            Image(systemName: item.symbol ?? "rectangle.split.2x1").foregroundStyle(.secondary)
                            VStack(alignment: .leading, spacing: 3) {
                                Text(item.title).fontWeight(.medium).fixedSize(horizontal: false, vertical: true)
                                if let subtitle = item.subtitle {
                                    Text(subtitle).foregroundStyle(.secondary)
                                }
                            }
                            Spacer()
                            if let detail = item.detail { Text(detail).foregroundStyle(.secondary) }
                        }.padding(.horizontal, 12).padding(.vertical, 9)
                         .background(item.id.hasPrefix("note") ? Color.orange.opacity(0.09) : Color.clear)
                        if item.id != question.items.last?.id { Divider() }
                    }
                }
            }
            .frame(height: min(310, CGFloat(question.items.count) * 58))
            .background(.quaternary.opacity(0.45), in: RoundedRectangle(cornerRadius: 10))
            HStack {
                Spacer()
                Button("Cancel") { finish() }
                if let confirm = question.confirm {
                    Button { finish("yes") } label: {
                        HStack {
                            Text(confirm)
                            Text("⌘↩").opacity(0.75)
                        }
                    }.buttonStyle(.borderedProminent)
                } else {
                    Button("Back to choices") { finish("back") }
                }
            }.controlSize(.large)
        }.padding(22).frame(width: 656).background(Color(nsColor: .windowBackgroundColor))
        .onAppear {
            NSEvent.addLocalMonitorForEvents(matching: .keyDown) { event in
                switch event.keyCode {
                case 53: finish()
                case 123: finish("back")
                case 36, 76:
                    if question.confirm != nil && event.modifierFlags.contains(.command) { finish("yes") }
                    return nil
                default: return event
                }
            }
        }
    }
}

struct HandoffEditor: View {
    let title: String
    let hint: String
    @State var text: String
    @State private var failed = false
    @FocusState private var editing: Bool

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            Label(title, systemImage: "doc.on.clipboard")
                .font(.system(size: 18, weight: .semibold))
            Text(hint).foregroundStyle(.secondary).font(.system(size: 13))
            TextEditor(text: $text).focused($editing)
                .font(.system(size: 14)).scrollContentBackground(.hidden)
                .padding(10).frame(height: 274)
                .background(Color(nsColor: .textBackgroundColor), in: RoundedRectangle(cornerRadius: 10))
                .overlay(RoundedRectangle(cornerRadius: 10).strokeBorder(.secondary.opacity(0.25)))
            Text(failed ? "The clipboard was unavailable. Try again." : "Paste with ⌘V in the new chat, then press Return to send.")
                .foregroundStyle(.secondary).font(.system(size: 13))
            HStack {
                Button("Cancel") { finish() }.keyboardShortcut(.cancelAction)
                Spacer()
                Button("Copy & open split", action: copyDraft)
                    .keyboardShortcut(.return, modifiers: .command).buttonStyle(.borderedProminent)
                    .disabled(text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
            }.controlSize(.large)
        }.padding(.horizontal, 22).padding(.top, 18).padding(.bottom, 18).frame(width: 656)
         .background(Color(nsColor: .windowBackgroundColor))
         .onAppear {
             editing = true
             NSEvent.addLocalMonitorForEvents(matching: .keyDown) { event in
                 if event.keyCode == 53 { finish() }
                 if event.keyCode == 36 && event.modifierFlags.contains(.command) {
                     copyDraft()
                     return nil
                 }
                 return event
             }
         }
    }

    func copyDraft() {
        guard !text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else { return }
        let board = NSPasteboard.general
        board.prepareForNewContents(with: .currentHostOnly)
        guard board.setString(text, forType: .string) else { failed = true; return }
        finish("copied")
    }
}

final class CloseHandler: NSObject, NSWindowDelegate {
    func windowWillClose(_ notification: Notification) { finish() }
}

let input = FileHandle.standardInput.readDataToEndOfFile()
let question = try JSONDecoder().decode(Question.self, from: input)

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
let host: NSView
if let draft = question.draft {
    let menu = NSMenu()
    let edit = NSMenu(title: "Edit")
    edit.addItem(withTitle: "Undo", action: Selector(("undo:")), keyEquivalent: "z")
    edit.addItem(withTitle: "Redo", action: Selector(("redo:")), keyEquivalent: "Z")
    edit.addItem(withTitle: "Cut", action: #selector(NSText.cut(_:)), keyEquivalent: "x")
    edit.addItem(withTitle: "Copy", action: #selector(NSText.copy(_:)), keyEquivalent: "c")
    edit.addItem(withTitle: "Paste", action: #selector(NSText.paste(_:)), keyEquivalent: "v")
    edit.addItem(withTitle: "Select All", action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")
    menu.addItem(withTitle: "Edit", action: nil, keyEquivalent: "").submenu = edit
    app.mainMenu = menu
    host = NSHostingView(rootView: HandoffEditor(title: question.title, hint: question.hint ?? "", text: draft))
} else if question.review == true {
    host = NSHostingView(rootView: SwitchReview(question: question))
} else {
    let panel = Panel(question: question)
    guard !panel.choices.isEmpty else { finish() }
    host = NSHostingView(rootView: panel)
}
window.contentView = host
window.setContentSize(host.fittingSize)
window.center()
window.makeKeyAndOrderFront(nil)
app.activate(ignoringOtherApps: true)
app.run()
