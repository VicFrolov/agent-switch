import AppKit
import SwiftUI

struct Meter: Decodable {
    let window: String
    let percent: Double
    let reset: String
}

struct Choice: Decodable, Identifiable {
    let id, title: String
    let pick, sessionKey, sessionName, paneName, machine: String?
    let tab, pane: Int?
    let subtitle, detail, symbol, age, details, provider: String?
    let updatedAt: TimeInterval?
    let meters: [Meter]?
    let active: Bool?
    let identity: String?
}

struct Question: Decodable {
    let title: String
    let version, hostVersion, launcherVersion: String?
    let managed, selectable, autoUpdate, copyChats: Bool?
    let placeholder, problem: String?
    let hint, selectedID, draft: String?
    let items: [Choice]
    let accounts, refreshing, review: Bool?
    let confirm: String?
    let route: [String: String]?
}

func finish(_ id: String = "", selected: [String]? = nil) -> Never {
    struct Answer: Encodable {
        let id: String
        let selected: [String]?
    }
    FileHandle.standardOutput.write(try! JSONEncoder().encode(Answer(id: id, selected: selected)))
    exit(0)
}

struct LimitBar: View {
    static let resetWidth: CGFloat = 148
    private let barWidth: CGFloat = 68
    let meter: Meter
    var color: Color {
        if meter.percent >= 95 { return .red }
        if meter.percent >= 75 { return .orange }
        return .teal
    }
    var body: some View {
        HStack(spacing: 9) {
            Text(meter.window).monospacedDigit().lineLimit(1).frame(minWidth: 24, alignment: .trailing)
            ZStack(alignment: .leading) {
                Capsule().fill(Color.secondary.opacity(0.18)).frame(width: barWidth)
                Capsule().fill(color).frame(width: barWidth * min(100, max(0, meter.percent)) / 100)
            }.frame(height: 6)
            Text(meter.percent.formatted(.number.precision(.fractionLength(0...1))) + "%")
                .fontWeight(.semibold).monospacedDigit().lineLimit(1)
                .frame(width: 46, alignment: .trailing)
            Text(meter.reset).foregroundStyle(.secondary).monospacedDigit()
                .lineLimit(1).frame(width: Self.resetWidth, alignment: .trailing)
        }.font(.system(size: 13))
    }
}

struct Reading: Decodable {
    let name: String
    let identity: String?
    let meters: [Meter]?
    let age, details: String?
    let updatedAt: TimeInterval?
}

struct TokenRow: Decodable {
    let tags: [String: String]
    let requests, input, output, written, cached: Int

    func tokens(_ includeReads: Bool) -> Int {
        input + output + written + (includeReads ? cached : 0)
    }
}

struct TokenReport: Decodable {
    let rows: [TokenRow]?
    let unassigned: Int?
    let incomplete: Bool?
    let error: String?

    static func load(_ profile: String, _ period: String) -> TokenReport {
        let process = Process()
        let pipe = Pipe()
        process.executableURL = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent(".local/bin/claude-switch")
        process.arguments = ["_breakdown", profile, period]
        process.standardOutput = pipe
        process.standardInput = FileHandle.nullDevice
        process.standardError = FileHandle.nullDevice
        do {
            try process.run()
            let data = pipe.fileHandleForReading.readDataToEndOfFile()
            return try JSONDecoder().decode(TokenReport.self, from: data)
        } catch {
            return TokenReport(rows: nil, unassigned: nil, incomplete: nil, error: "Unable to read local Claude usage.")
        }
    }
}

struct TokenBreakdown: View {
    let account: Choice
    @Environment(\.dismiss) private var dismiss
    @State private var period = "24h"
    @State private var report: TokenReport?
    @State private var includeReads = false

    var body: some View {
        VStack(spacing: 15) {
            HStack(spacing: 12) {
                Image(systemName: "chart.bar.fill").font(.title2).foregroundStyle(.orange)
                VStack(alignment: .leading, spacing: 2) {
                    Text("Token breakdown").font(.system(size: 17, weight: .semibold))
                    Text(account.title + "  ·  This Mac").foregroundStyle(.secondary).lineLimit(1)
                }
                Spacer()
                Picker("Last", selection: $period) {
                    ForEach(["5h", "24h", "7d"], id: \.self) { Text($0) }
                }.pickerStyle(.segmented).fixedSize().disabled(report == nil)
                Button("Done") { dismiss() }.keyboardShortcut(.defaultAction)
            }
            Divider()
            if let report {
                if let error = report.error {
                    Text(error).frame(maxHeight: .infinity)
                } else if let rows = report.rows, !rows.isEmpty {
                    TokenTable(rows: rows, includeReads: $includeReads)
                } else {
                    Text("No Claude responses matched this account in the last \(period).")
                        .foregroundStyle(.secondary).frame(maxHeight: .infinity)
                }
                if let missing = report.unassigned, missing > 0 {
                    Text("Skipped \(missing) responses with unclear ownership across profiles.")
                        .font(.caption).foregroundStyle(.secondary)
                }
                if report.incomplete == true {
                    Text("Some local records could not be read.").font(.caption).foregroundStyle(.secondary)
                }
            } else {
                ProgressView("Reading local Claude history…").frame(maxHeight: .infinity)
            }
        }.padding(20).frame(width: 636, height: 500)
        .background(Color(nsColor: .windowBackgroundColor))
        .task(id: period) {
            report = nil
            let profile = account.id, window = period
            let result = await Task.detached { TokenReport.load(profile, window) }.value
            if !Task.isCancelled { report = result }
        }
    }
}

struct TokenTable: View {
    let rows: [TokenRow]
    @Binding var includeReads: Bool
    @State private var group = "Sessions"
    @State private var search = ""
    @State private var filters: [(group: String, label: String)] = []
    let dimensions = ["Sessions", "Branches", "Agents", "Runs", "Activity", "Models", "Skills", "MCP"]

    struct Bucket: Identifiable {
        let id: String
        let count: Int
        let rows: [TokenRow]

        var details: String {
            let input = rows.reduce(0) { $0 + $1.input }
            let output = rows.reduce(0) { $0 + $1.output }
            let written = rows.reduce(0) { $0 + $1.written }
            let cached = rows.reduce(0) { $0 + $1.cached }
            return "\(id)\n\(input.formatted()) input · \(output.formatted()) output\n" +
                   "\(written.formatted()) cache writes · \(cached.formatted()) cache reads"
        }
    }

    var body: some View {
        let available = dimensions.filter { key in !filters.contains { $0.group == key } }
        let matches = rows.filter { row in filters.allSatisfy { row.tags[$0.group] == $0.label } }
        let groups = Dictionary(grouping: matches) { $0.tags[group] ?? "Unknown" }
        let buckets: [Bucket] = groups.map { key, values in
            let count = values.reduce(0) { $0 + $1.tokens(includeReads) }
            return Bucket(id: key, count: count, rows: values)
        }.sorted { left, right in
            if left.count == right.count { return left.id < right.id }
            return left.count > right.count
        }
        let total = buckets.reduce(0) { $0 + $1.count }
        let visible = search.isEmpty ? buckets : buckets.filter { $0.id.localizedCaseInsensitiveContains(search) }
        let requests = matches.reduce(0) { $0 + $1.requests }
        VStack(alignment: .leading, spacing: 11) {
            if !filters.isEmpty {
                HStack {
                    Button { group = filters.removeLast().group } label: {
                        Image(systemName: "chevron.left")
                    }.help("Go back one level")
                    let path = filters.map(\.label).joined(separator: "  ›  ")
                    Text(path).lineLimit(1).truncationMode(.middle).help(path)
                    Spacer()
                    Button("Clear filters") { filters = []; group = "Sessions" }.buttonStyle(.link)
                }
            }
            HStack(alignment: .firstTextBaseline) {
                Text(total, format: .number).font(.system(size: 24, weight: .semibold)).monospacedDigit()
                Text("tokens  ·  \(requests) responses").foregroundStyle(.secondary)
                Spacer()
                Toggle("Include cache reads", isOn: $includeReads)
                    .toggleStyle(.switch).controlSize(.small)
                    .help("\(matches.reduce(0) { $0 + $1.cached }.formatted()) cached tokens reused")
            }
            Picker("Group by", selection: $group) {
                ForEach(available, id: \.self) { Text($0) }
            }.labelsHidden().pickerStyle(.segmented)
            HStack(spacing: 7) {
                Image(systemName: "magnifyingglass").foregroundStyle(.secondary)
                TextField("Filter " + group.lowercased(), text: $search).textFieldStyle(.plain)
                if !search.isEmpty {
                    let tokens = visible.reduce(0) { $0 + $1.count }
                    let share = Double(tokens) / Double(max(total, 1))
                    Text("\(visible.count) of \(buckets.count)  ·  \(tokens.formatted()) tokens").foregroundStyle(.secondary)
                    Text(share, format: .percent.precision(.fractionLength(0...1))).fontWeight(.medium)
                    Button { search = "" } label: {
                        Image(systemName: "xmark.circle.fill").foregroundStyle(.secondary)
                    }.buttonStyle(.plain).help("Clear search")
                }
            }.padding(.horizontal, 8).frame(height: 28)
             .background(.quaternary.opacity(0.55), in: RoundedRectangle(cornerRadius: 7))
             .onChange(of: group) { _, _ in search = "" }
            ScrollView {
                LazyVStack(spacing: 0) {
                    ForEach(visible) { bucket in
                        let share = Double(bucket.count) / Double(max(1, total))
                        Button {
                            let remaining = available.filter { $0 != group }
                            guard let first = remaining.first else { return }
                            filters.append((group, bucket.id))
                            let next = ["Sessions": "Agents", "Agents": "Runs", "Runs": "Activity"][group] ?? "Sessions"
                            group = remaining.contains(next) ? next : first
                        } label: {
                            HStack(spacing: 10) {
                                Text(bucket.id).lineLimit(1).truncationMode(.middle)
                                Spacer(minLength: 0)
                                ZStack(alignment: .leading) {
                                    Capsule().fill(Color.secondary.opacity(0.14))
                                    Capsule().fill(Color.teal).frame(width: 96 * share)
                                }.frame(width: 96, height: 6)
                                Text(share, format: .percent.precision(.fractionLength(0...1)))
                                    .fontWeight(.medium).frame(width: 56, alignment: .trailing)
                                Text(bucket.count, format: .number).foregroundStyle(.secondary)
                                    .frame(width: 102, alignment: .trailing)
                                if available.count > 1 {
                                    Image(systemName: "chevron.right").font(.caption).foregroundStyle(.tertiary)
                                }
                            }.monospacedDigit().padding(.vertical, 9).padding(.horizontal, 5).contentShape(Rectangle())
                        }.buttonStyle(.plain).help(bucket.details)
                        Divider()
                    }
                }.padding(.trailing, 7)
            }.id(group).overlay { if visible.isEmpty { Text("No matches").foregroundStyle(.secondary) } }
            Text("Shares of the selected local tokens. Plan limits are calculated separately.\n" +
                 (group == "Activity" ? "Test commands launch known runners. Test results count replies linked to their output." :
                  "Click a row to narrow the breakdown. Hover for input, output and cache details."))
                .font(.callout).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
        }
    }
}

struct AccountMatch: Decodable {
    let host, name, detail: String
    let match: Bool

    var title: String {
        if name.isEmpty { return host }
        let account = name.hasPrefix("codex:") ? "Codex · " + String(name.dropFirst(6)) : "Claude · " + name
        return account + "  ·  " + host
    }
}

struct MachineStatus: Decodable {
    let host, detail: String
    let ready: Bool
}

struct Presence: Decodable {
    let email: String?
    let machines: [MachineStatus]
}

struct MacReport: Decodable {
    let accounts: [String: Presence]
    let rows: [AccountMatch]
}

func groupedAccounts(_ rows: [Choice]) -> [Choice] {
    var indexes: [String: Int] = [:]
    var result: [Choice] = []
    for row in rows {
        // Only a complete Claude identity includes both the account and its organization.
        if row.provider == "claude", let key = row.identity,
           key.range(of: #"\Aclaude:[a-f0-9]{64}\z"#, options: .regularExpression) != nil {
            if let index = indexes[key] {
                if row.active == true || (row.id == "default" && result[index].active != true) {
                    result[index] = row
                }
                continue
            }
            indexes[key] = result.count
        }
        result.append(row)
    }
    return result
}

struct DeviceLine: View {
    let states: [MachineStatus]?
    let checking: Bool

    var body: some View {
        HStack(spacing: 10) {
            if let states, !checking {
                ForEach(Array(states.prefix(2).enumerated()), id: \.offset) { index, state in
                    HStack(spacing: 4) {
                        Circle().fill(state.ready ? Color.green : Color.secondary.opacity(0.5)).frame(width: 7, height: 7)
                        Text(state.host).lineLimit(1).truncationMode(.middle)
                    }
                    .fixedSize(horizontal: index == 0, vertical: true)
                    .accessibilityElement(children: .ignore)
                    .accessibilityLabel(state.host + ", " + state.detail)
                    .help(state.host + " · " + state.detail)
                }
                if states.count > 2 {
                    Text("+\(states.count - 2)").help("Open Check Macs to see all hosts")
                }
            } else {
                Text(checking ? "Checking sign-ins…" : "Status unavailable")
            }
        }
    }
}

struct MacAccounts: View {
    @Binding var separateNicknames: Bool
    let hasAliases: Bool
    let rows: [AccountMatch]
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                Label("Saved nicknames across Macs", systemImage: "desktopcomputer").font(.headline)
                Spacer()
                Button("Done") { dismiss() }.keyboardShortcut(.defaultAction)
            }
            Text("Green means the nickname and login match on that Mac, including the Claude organization. Gray means missing, different or unverified.")
                .foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            if hasAliases {
                Toggle("Show each saved nickname separately", isOn: $separateNicknames)
            }
            if rows.isEmpty {
                Text("No other Rex hosts configured. You can use all accounts on this Mac.")
            } else {
                ScrollView {
                    VStack(alignment: .leading, spacing: 14) {
                        ForEach(rows.indices, id: \.self) { i in
                            let row = rows[i]
                            HStack(alignment: .top) {
                                Image(systemName: row.match ? "checkmark.circle.fill" : "exclamationmark.triangle.fill")
                                    .foregroundStyle(row.match ? Color.teal : Color.orange)
                                VStack(alignment: .leading, spacing: 3) {
                                    Text(row.title).fontWeight(.medium)
                                    Text(row.detail).foregroundStyle(.secondary).textSelection(.enabled)
                                }
                                Spacer()
                            }
                        }
                    }
                }.frame(height: min(300, CGFloat(rows.count) * 66))
            }
        }.frame(width: 475).padding(22)
    }
}

func panelRequest<T: Decodable>(_ arguments: [String], _ input: Any) -> T? {
    let process = Process()
    let pipe = Pipe()
    let payload = Pipe()
    process.executableURL = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent(".local/bin/claude-switch")
    process.arguments = arguments
    process.standardOutput = pipe
    process.standardInput = payload
    process.standardError = FileHandle.nullDevice
    do {
        let encoded = try JSONSerialization.data(withJSONObject: input)
        try process.run()
        try payload.fileHandleForWriting.write(contentsOf: encoded)
        try payload.fileHandleForWriting.close()
        let data = pipe.fileHandleForReading.readDataToEndOfFile()
        return try JSONDecoder().decode(T.self, from: data)
    } catch {
        return nil
    }
}

struct HostReadings: Decodable {
    let profiles: [Reading]
}

struct Panel: View {
    let question: Question
    let items: [Choice]
    let grouped: [Choice]
    @State private var selectedID: String?
    @State private var provider: String
    @State private var separateNicknames = false
    @State private var refreshing = false
    @State private var readings: [String: Reading] = [:]
    @State private var hover: String?
    @State private var comparing = false
    @State private var report: MacReport?
    @State private var showingMacs = false
    @State private var showingVersion = false
    @State private var autoUpdate: Bool
    @State private var savingUpdate = false
    @State private var updateError = false
    @State private var inspecting: Choice?
    var accounts: Bool { question.accounts == true }
    var accountItems: [Choice] { separateNicknames ? items : grouped }
    var claudeCount: Int { accountItems.filter { $0.provider == "claude" }.count }
    var codexCount: Int { accountItems.filter { $0.provider == "codex" }.count }
    var choices: [Choice] {
        if !accounts { return items }
        return accountItems.filter { $0.provider == nil || $0.provider == provider }
    }
    var selected: Int { choices.firstIndex { $0.id == selectedID } ?? 0 }

    init(question: Question) {
        self.question = question
        _autoUpdate = State(initialValue: question.autoUpdate == true)
        let rows = question.items.filter { question.accounts != true || !["+", "@refresh"].contains($0.id) }
        items = rows
        grouped = question.accounts == true ? groupedAccounts(rows) : rows
        _selectedID = State(initialValue: question.selectedID)
        let agent = rows.first { $0.id == question.selectedID }?.provider ?? rows.first { $0.provider != nil }?.provider
        _provider = State(initialValue: agent ?? "claude")
    }

    var rowHeight: CGFloat { accounts ? 78 : 60 }

    var listHeight: CGFloat {
        // Reserve the taller tab, including actions shared by both tabs.
        let count = accounts ? accountItems.count - min(claudeCount, codexCount) : items.count
        return min(CGFloat(count) * (rowHeight + 2) + 4, 390)
    }

    var providerPicker: some View {
        Picker("Agent", selection: $provider) {
            Text("Claude (\(claudeCount))").tag("claude")
            Text("Codex (\(codexCount))").tag("codex")
        }
        .labelsHidden().pickerStyle(.segmented).controlSize(.regular).frame(width: 184)
        .onChange(of: provider) { _, value in
            let rows = choices.filter { $0.provider == value }
            selectedID = (rows.first { $0.active == true } ?? rows.first)?.id
            hover = nil
        }
    }

    func toolbarLabel(_ title: String, icon: String, busy: Bool) -> some View {
        HStack(spacing: 6) {
            ZStack {
                if busy {
                    ProgressView().controlSize(.small)
                } else {
                    Image(systemName: icon)
                }
            }.frame(width: 16, height: 16)
            Text(title)
        }.font(.system(size: 13, weight: .medium)).foregroundStyle(.secondary)
         .accessibilityElement(children: .ignore).accessibilityLabel(title)
         .accessibilityValue(busy ? "In progress" : "")
    }

    var body: some View {
        VStack(spacing: 0) {
            HStack(spacing: 10) {
                if accounts {
                    Text(question.route?["server"].map { "Accounts · " + $0 } ?? question.title)
                        .font(.system(size: 18, weight: .semibold)).lineLimit(1)
                        .truncationMode(.middle).help(question.title)
                        .frame(minWidth: 0, maxWidth: .infinity, alignment: .leading)
                    if claudeCount > 0 && codexCount > 0 {
                        providerPicker
                    }
                    HStack(spacing: 14) {
                        Button { showingMacs = true } label: {
                            toolbarLabel("Check Macs", icon: "desktopcomputer", busy: comparing)
                        }.disabled(comparing).help("Check sign-ins and saved nicknames")
                        Button { refresh(force: true) } label: {
                            toolbarLabel("Refresh", icon: "arrow.clockwise", busy: refreshing)
                        }.disabled(refreshing).keyboardShortcut("r", modifiers: [.command])
                         .help("Refresh account usage")
                    }.buttonStyle(.plain).frame(minWidth: 0, maxWidth: .infinity, alignment: .trailing)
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
                HStack(spacing: 9) {
                    Text("ACCOUNT")
                    Spacer()
                    Text("LIMIT USED")
                    Text("RESETS").frame(width: LimitBar.resetWidth, alignment: .trailing)
                }
                .font(.system(size: 10.5, weight: .semibold)).tracking(0.7).foregroundStyle(.secondary)
                .padding(.leading, 23).padding(.trailing, 61).padding(.bottom, 4)
            }
            ScrollViewReader { reader in
                ScrollView {
                    LazyVStack(spacing: 2) {
                        ForEach(Array(choices.enumerated()), id: \.element.id) { index, item in
                            HStack(spacing: 0) {
                                row(item, index)
                                if accounts {
                                    if question.route == nil && item.provider == "claude" {
                                        Button { inspecting = item } label: {
                                            Image(systemName: "chart.bar.fill").foregroundStyle(Color.accentColor)
                                                .frame(width: 38, height: 38).contentShape(Rectangle())
                                        }.buttonStyle(.plain).help("Token breakdown for " + item.title + " (⌘U)")
                                         .accessibilityLabel("Token breakdown for " + item.title)
                                    } else {
                                        Color.clear.frame(width: 38, height: 1)
                                    }
                                }
                            }.id(item.id)
                        }
                    }.padding(.horizontal, 10).padding(.vertical, 2)
                }.id(provider)
                .onAppear { reader.scrollTo(choices[selected].id, anchor: .center) }
                .onChange(of: choices[selected].id) { _, id in reader.scrollTo(id, anchor: .center) }
            }.frame(height: listHeight)
            Divider().padding(.top, 7)
            HStack(spacing: 14) {
                if accounts {
                    Button { finish("+") } label: {
                        Label("Add account", systemImage: "plus.circle").font(.system(size: 13, weight: .medium))
                    }.buttonStyle(.plain).foregroundStyle(Color.accentColor)
                    if let version = question.version {
                        Button { showingVersion.toggle() } label: {
                            Label("v" + version, systemImage: "info.circle").font(.system(size: 12))
                        }.buttonStyle(.plain).foregroundStyle(.secondary)
                        .popover(isPresented: $showingVersion) {
                            VStack(alignment: .leading, spacing: 8) {
                                Text("Picker · \(version)").bold()
                                if let host = question.route?["server"] {
                                    Text("\(host) · \(question.hostVersion ?? "Unknown version")")
                                    if question.hostVersion != version {
                                        Text("Run cs update on each Mac to match versions.").foregroundStyle(.orange)
                                    }
                                } else { Text("This Mac") }
                                if question.managed == true {
                                    Text("Pane launcher · \(question.launcherVersion ?? "Earlier build")")
                                    if question.launcherVersion != (question.hostVersion ?? version) {
                                        Text("You can use this picker now. Relaunch the chat when convenient to update its launcher.")
                                    }
                                }
                                Divider()
                                Toggle("Check for updates daily", isOn: Binding(get: { autoUpdate }, set: saveAutoUpdate))
                                    .toggleStyle(.switch).disabled(savingUpdate)
                                Text("Automatic installation requires a trusted SSH release signer. Run cs auto-update status to check for updates.")
                                    .font(.caption).foregroundStyle(.secondary)
                                if updateError { Text("Couldn’t save. Try cs auto-update in a shell.").foregroundStyle(.orange) }
                            }.frame(width: 260, alignment: .leading).padding(15).fixedSize(horizontal: false, vertical: true)
                        }
                    }
                }
                Spacer()
                if accounts && question.route == nil && choices[selected].provider == "claude" {
                    Button { inspecting = choices[selected] } label: {
                        keyHint("⌘U", "Tokens")
                    }.buttonStyle(.plain)
                }
                keyHint("↑ ↓", "Navigate")
                keyHint("↩", accounts ? "See options" : "Choose")
                keyHint("esc", "Close")
            }.padding(.vertical, 11).padding(.horizontal, 21)
        }.frame(width: accounts ? 694 : 656).background(Color(nsColor: .windowBackgroundColor))
        .sheet(isPresented: $showingMacs) {
            MacAccounts(separateNicknames: $separateNicknames, hasAliases: grouped.count != items.count,
                        rows: report?.rows ?? [AccountMatch(host: "Check unavailable", name: "",
                            detail: "Check Rex and refresh to try again.", match: false)])
        }
        .sheet(item: $inspecting) { item in TokenBreakdown(account: item) }
        .onAppear {
            if accounts { compare() }
            if question.refreshing == true { refresh(force: false) }
            NSEvent.addLocalMonitorForEvents(matching: .keyDown) { event in
                if showingVersion { return event }
                if showingMacs {
                    if event.keyCode == 53 { showingMacs = false; return nil }
                    return event
                }
                if inspecting != nil {
                    if event.keyCode == 53 { inspecting = nil; return nil }
                    return event
                }
                if accounts && event.modifierFlags.contains(.command) && event.charactersIgnoringModifiers == "u"
                    && question.route == nil && choices[selected].provider == "claude" {
                    inspecting = choices[selected]
                    return nil
                }
                switch event.keyCode {
                case 53: finish()
                case 125: selectedID = choices[(selected + 1) % choices.count].id
                case 126: selectedID = choices[(selected + choices.count - 1) % choices.count].id
                case 36, 76: finish(choices[selected].id)
                case 123 where !accounts: finish("back")
                case 123, 124:
                    let destination = provider == "claude" ? "codex" : "claude"
                    guard accounts && items.contains(where: { $0.provider == destination }) else { return event }
                    provider = destination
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

    func compare() {
        guard !comparing else { return }
        comparing = true
        var expected: [String: String] = [:]
        for item in items where item.provider != nil { expected[item.id] = item.identity ?? "" }
        let request = ["expected": expected, "route": question.route ?? [:]]
        DispatchQueue.global(qos: .userInitiated).async {
            let result: MacReport? = panelRequest(["_presence"], request)
            DispatchQueue.main.async {
                report = result
                comparing = false
            }
        }
    }

    func saveAutoUpdate(_ enabled: Bool) {
        struct Setting: Decodable { let enabled: Bool }
        savingUpdate = true
        DispatchQueue.global(qos: .userInitiated).async {
            let reply: Setting? = panelRequest(["_updates", enabled ? "on" : "off"], [:])
            DispatchQueue.main.async {
                if let reply { autoUpdate = reply.enabled }
                updateError = reply?.enabled != enabled
                savingUpdate = false
            }
        }
    }

    func refresh(force: Bool) {
        refreshing = true
        if force { compare() }
        DispatchQueue.global(qos: .userInitiated).async {
            let results: [Reading]
            if let route = question.route {
                let reply: HostReadings? = panelRequest(["_view"], [
                    "route": route, "request": ["op": "meters", "force": force] as [String: Any]
                ])
                results = reply?.profiles ?? []
            } else {
                results = panelRequest(force ? ["_meters", "force"] : ["_meters"], [:]) ?? []
            }
            DispatchQueue.main.async {
                readings = Dictionary(results.map { ($0.name, $0) }, uniquingKeysWith: { _, last in last })
                refreshing = false
            }
        }
    }

    func updateTime(_ timestamp: TimeInterval, compact: Bool = false) -> String {
        let date = Date(timeIntervalSince1970: timestamp)
        let format = DateFormatter()
        format.locale = Locale(identifier: "en_US_POSIX")
        format.dateFormat = "h:mm a"
        if !Calendar.current.isDateInToday(date) {
            format.dateFormat = compact ? "MMM d" : "MMM d, h:mm a"
        }
        return format.string(from: date)
    }

    func statusLine(_ presence: Presence?, stamp: String, stale: Bool, compact: String? = nil) -> some View {
        HStack(spacing: 12) {
            DeviceLine(states: presence?.machines, checking: comparing)
            HStack(spacing: 4) {
                Image(systemName: stale ? "clock.badge.exclamationmark" : "clock")
                Text(compact ?? stamp).monospacedDigit()
            }.fixedSize().accessibilityElement(children: .ignore)
             .accessibilityLabel("Usage last updated at " + stamp)
             .help("Usage last updated at " + stamp)
        }
    }

    func row(_ item: Choice, _ index: Int) -> some View {
        let reading = readings[item.id].flatMap { $0.identity == item.identity ? $0 : nil }
        let bars = reading.map { $0.meters ?? [] } ?? item.meters ?? []
        let updated = reading == nil ? item.updatedAt : reading?.updatedAt
        let stamp = updated.map { updateTime($0) }
        let stale = updated.map { Date().timeIntervalSince1970 - $0 >= 300 } ?? false
        let age = reading == nil ? item.age : reading?.age
        let presence = comparing ? nil : report?.accounts[item.id]
        let subtitle = presence?.email ?? item.subtitle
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
                            Label("Active here", systemImage: "checkmark.circle.fill")
                                .font(.system(size: 12, weight: .semibold)).foregroundStyle(Color.accentColor)
                                .fixedSize()
                        }
                    }
                    if let subtitle {
                        Text(subtitle).font(.system(size: 13)).foregroundStyle(.secondary)
                            .lineLimit(accounts ? 1 : 2).truncationMode(accounts ? .middle : .tail)
                    }
                    if accounts && item.provider != nil {
                        Group {
                            if let stamp, let updated {
                                ViewThatFits(in: .horizontal) {
                                    statusLine(presence, stamp: stamp, stale: stale).fixedSize()
                                    statusLine(presence, stamp: stamp, stale: stale, compact: updateTime(updated, compact: true))
                                }
                            } else {
                                HStack(spacing: 12) {
                                    DeviceLine(states: presence?.machines, checking: comparing)
                                    if let age { Text(age).lineLimit(1) }
                                }
                            }
                        }.font(.system(size: 12)).foregroundStyle(.secondary)
                    }
                }
                Spacer(minLength: 2)
                if !bars.isEmpty {
                    VStack(alignment: .trailing, spacing: 5) {
                        ForEach(bars.indices, id: \.self) { LimitBar(meter: bars[$0]) }
                    }.fixedSize()
                } else if accounts && item.provider != nil {
                    Text(refreshing ? "Checking usage…" : "No reading yet")
                        .font(.system(size: 13)).foregroundStyle(.secondary).fixedSize()
                        .padding(.trailing, LimitBar.resetWidth + 9)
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
        }.help([item.title, subtitle, stamp.map { "Last updated at " + $0 },
                presence?.machines.map { $0.host + " · " + $0.detail }.joined(separator: "\n"),
                reading == nil ? (item.details ?? item.detail) : reading?.details].compactMap { $0 }.joined(separator: " · "))
    }
}

struct SessionGroup: Identifiable {
    let id, title, machine: String
    var rows: [Choice]
    var keys: Set<String> { Set(rows.compactMap(\.pick)) }
}

struct PaneReview: View {
    let question: Question
    let groups: [SessionGroup]
    let all: Set<String>
    @State private var selected: Set<String>
    @State private var collapsed: Set<String> = []

    init(question: Question) {
        self.question = question
        var groups: [SessionGroup] = []
        for item in question.items where item.pick != nil {
            let machine = item.machine ?? question.route?["server"] ?? "This Mac"
            let key = machine + "/" + (item.sessionKey ?? item.id)
            if let i = groups.firstIndex(where: { $0.id == key }) {
                groups[i].rows.append(item)
            } else {
                groups.append(SessionGroup(id: key, title: item.sessionName ?? "Session", machine: machine, rows: [item]))
            }
        }
        self.groups = groups
        let keys = Set(question.items.compactMap(\.pick))
        all = keys
        _selected = State(initialValue: keys)
    }

    func checkbox(_ label: String, keys: Set<String>) -> some View {
        let checked = keys.isSubset(of: selected)
        let partial = !checked && !keys.isDisjoint(with: selected)
        let icon = checked ? "checkmark.square.fill" : (partial ? "minus.square.fill" : "square")
        return Button {
            if checked { selected.subtract(keys) } else { selected.formUnion(keys) }
        } label: {
            HStack(spacing: 8) {
                Image(systemName: icon).font(.system(size: 16)).foregroundColor(checked || partial ? .accentColor : .secondary)
                Text(label).lineLimit(1)
            }.contentShape(Rectangle())
        }.buttonStyle(.plain).accessibilityValue(checked ? "Selected" : (partial ? "Partially selected" : "Not selected"))
    }

    func section(_ group: SessionGroup) -> some View {
        VStack(spacing: 0) {
            HStack(spacing: 9) {
                Button {
                    if !collapsed.insert(group.id).inserted { collapsed.remove(group.id) }
                } label: {
                    Image(systemName: collapsed.contains(group.id) ? "chevron.right" : "chevron.down")
                        .font(.system(size: 11, weight: .bold)).frame(width: 16, height: 22)
                }.buttonStyle(.plain).foregroundStyle(.secondary).accessibilityLabel("Toggle session panes")
                checkbox(group.title, keys: group.keys).font(.system(size: 14, weight: .semibold)).help(group.title)
                Text(group.machine).font(.caption).foregroundStyle(.secondary)
                Spacer()
                Text("\(selected.intersection(group.keys).count)/\(group.rows.count)").monospacedDigit().foregroundStyle(.secondary)
                Button("Only") { selected = group.keys }
                    .controlSize(.small).help("Select only \(group.title) on \(group.machine)")
            }.padding(.horizontal, 11).frame(height: 40).background(.quaternary.opacity(0.5))
            if !collapsed.contains(group.id) {
                ForEach(group.rows.sorted { ($0.tab ?? 0, $0.pane ?? 0) < ($1.tab ?? 0, $1.pane ?? 0) }) { item in
                    HStack(spacing: 12) {
                        if let key = item.pick {
                            let tab = item.tab.map { "Tab \($0)  ·  " } ?? ""
                            let pane = item.pane.map(String.init) ?? String(item.title.suffix(6))
                            let position = tab + "Pane " + pane
                            checkbox(item.paneName ?? position, keys: [key]).help(item.title)
                                .frame(width: 182, alignment: .leading)
                            Text(item.paneName == nil ? "" : position)
                                .font(.caption).monospacedDigit().foregroundStyle(.secondary)
                                .frame(width: 92, alignment: .leading)
                        }
                        Text(item.subtitle ?? "").lineLimit(1).foregroundStyle(.secondary).help(item.subtitle ?? "")
                        Spacer(minLength: 0)
                        Text(item.detail ?? "").font(.callout).lineLimit(1).foregroundStyle(.secondary)
                            .fixedSize()
                    }.padding(.leading, 36).padding(.trailing, 12).frame(height: 34)
                }
            }
        }.background(.background.opacity(0.5), in: RoundedRectangle(cornerRadius: 9))
            .clipShape(RoundedRectangle(cornerRadius: 9))
            .overlay(RoundedRectangle(cornerRadius: 9).strokeBorder(.quaternary))
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                Button { finish("back") } label: { Image(systemName: "chevron.left") }.buttonStyle(.plain)
                    .keyboardShortcut(.leftArrow, modifiers: [])
                    .accessibilityLabel("Back")
                Text(question.title).font(.system(size: 18, weight: .semibold))
            }
            HStack {
                checkbox("Select all", keys: all).fontWeight(.medium)
                Spacer()
                Text("\(selected.count) of \(all.count) selected").monospacedDigit().foregroundStyle(.secondary)
            }
            ScrollView {
                VStack(spacing: 9) {
                    ForEach(question.items.filter { $0.pick == nil }) { item in
                        Label(item.title, systemImage: "info.circle").foregroundStyle(.orange)
                            .frame(maxWidth: .infinity, alignment: .leading).fixedSize(horizontal: false, vertical: true)
                    }
                    ForEach(groups) { group in section(group) }
                }.padding(.trailing, 6)
            }.frame(height: min(374, CGFloat(groups.count * 50 + all.count * 34 + (question.items.count - all.count) * 52)))
            if let hint = question.hint { Text(hint).font(.callout).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true) }
            HStack {
                Spacer()
                Button("Cancel") { finish() }.keyboardShortcut(.cancelAction)
                Button((question.copyChats == true ? "Copy & switch " : "Switch ") + "\(selected.count) " + (selected.count == 1 ? "chat" : "chats") + "   ⌘↩") {
                    if !selected.isEmpty { finish("yes", selected: selected.sorted()) }
                }.buttonStyle(.borderedProminent).disabled(selected.isEmpty).keyboardShortcut(.return, modifiers: .command)
            }.controlSize(.large)
        }.padding(20).frame(width: 650).background(Color(nsColor: .windowBackgroundColor))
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
if question.placeholder != nil || question.problem != nil {
    let alert = NSAlert()
    alert.messageText = question.title
    alert.informativeText = question.problem ?? ""
    alert.addButton(withTitle: question.confirm ?? "Close")
    let field = NSTextField(frame: NSRect(x: 0, y: 0, width: 290, height: 24))
    if let placeholder = question.placeholder {
        field.placeholderString = placeholder
        alert.accessoryView = field
        alert.window.initialFirstResponder = field
        alert.addButton(withTitle: "Cancel")
    }
    app.activate(ignoringOtherApps: true)
    finish(alert.runModal() == .alertFirstButtonReturn ? field.stringValue : "")
}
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
} else if question.review == true && question.selectable == true && question.confirm != nil {
    host = NSHostingView(rootView: PaneReview(question: question))
} else if question.review == true {
    host = NSHostingView(rootView: SwitchReview(question: question))
} else {
    let panel = Panel(question: question)
    guard !panel.items.isEmpty else { finish() }
    host = NSHostingView(rootView: panel)
}
window.contentView = host
window.setContentSize(host.fittingSize)
window.center()
window.makeKeyAndOrderFront(nil)
app.activate(ignoringOtherApps: true)
app.run()
