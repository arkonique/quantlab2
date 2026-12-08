import SwiftUI

struct WorkspaceView: View {
    @EnvironmentObject var workspace: Workspace
    var body: some View {
        TabView {
            OverviewView().tabItem { Label("Workspace", systemImage: "square.grid.2x2") }
            CatalogView().tabItem { Label("Data", systemImage: "externaldrive") }
            ResearchView().tabItem { Label("Research", systemImage: "function") }
            ExperimentsView().tabItem { Label("Runs", systemImage: "list.bullet.rectangle") }
            SettingsView().tabItem { Label("Settings", systemImage: "gearshape") }
        }
        .task { if !workspace.token.isEmpty { await workspace.refresh() } }
        .alert("Workspace", isPresented: Binding(get: { workspace.error != nil }, set: { if !$0 { workspace.error = nil } })) { Button("OK") { workspace.error = nil } } message: { Text(workspace.error ?? "") }
    }
}

struct OverviewView: View {
    @EnvironmentObject var workspace: Workspace
    var body: some View {
        NavigationStack {
            List {
                Section {
                    VStack(alignment: .leading, spacing: 10) {
                        Text("QUANTLAB2").font(.caption.monospaced()).foregroundStyle(.mint)
                        Text("Your research, connected.").font(.title2.bold())
                        Text("A reproducible path from observations to tested hypotheses.").font(.subheadline).foregroundStyle(.secondary)
                    }.padding(.vertical, 12)
                }
                Section("Workspace status") {
                    LabeledContent("Service", value: workspace.connected ? "Connected" : "Not connected")
                    LabeledContent("C++ engine", value: workspace.health["native_available"].flag ? "Ready" : "Unavailable")
                    LabeledContent("Data sources", value: "\(workspace.sources.count)")
                    LabeledContent("Configured sources", value: "\(workspace.connections.count)")
                    LabeledContent("Saved experiments", value: "\(workspace.experiments.count)")
                }
                Section("Get started") {
                    Text("Set the service address and token in Settings, connect a data provider, then run a numerical experiment. No live prices are preloaded.").font(.subheadline).foregroundStyle(.secondary)
                    Button { Task { await workspace.refresh() } } label: { Label("Refresh workspace", systemImage: "arrow.clockwise") }.disabled(workspace.loading)
                }
                Section("Research integrity") {
                    Label("Shared C++ numerical engine", systemImage: "cpu")
                    Label("Versioned datasets and run receipts", systemImage: "checkmark.seal")
                    Text("Results describe assumptions and samples. They do not establish investment predictability.").font(.caption).foregroundStyle(.secondary)
                }
            }.navigationTitle("QuantLab2").refreshable { await workspace.refresh() }
        }
    }
}

struct CatalogView: View {
    @EnvironmentObject var workspace: Workspace
    @State private var search = ""
    var filtered: [JSONValue] { workspace.sources.filter { search.isEmpty || workspace.sourceName($0).localizedCaseInsensitiveContains(search) || $0["category"].text.localizedCaseInsensitiveContains(search) } }
    var body: some View {
        NavigationStack {
            List(filtered, id: \.self) { source in
                NavigationLink { SourceView(source: source) } label: {
                    VStack(alignment: .leading, spacing: 6) {
                        HStack { Text(workspace.sourceName(source)).font(.headline); Spacer(); if workspace.isConnected(source) { Image(systemName: "checkmark.circle.fill").foregroundStyle(.mint) } }
                        Text(source["category"].text).font(.caption).foregroundStyle(.secondary)
                        Text(source["status"].text.uppercased()).font(.caption2.monospaced()).foregroundStyle(source["status"].text == "implemented" ? Color.mint : Color.orange)
                    }.padding(.vertical, 3)
                }
            }.navigationTitle("Data catalog").searchable(text: $search, prompt: "Source or category").refreshable { await workspace.refresh() }
            .overlay { if workspace.sources.isEmpty { ContentUnavailableView("No sources loaded", systemImage: "externaldrive", description: Text("Connect to your QuantLab2 service in Settings.")) } }
        }
    }
}

struct SourceView: View {
    @EnvironmentObject var workspace: Workspace
    let source: JSONValue
    @State private var credentials: [String: String] = [:]
    @State private var permitted = false
    @State private var busy = false
    @State private var saved = false
    @State private var parameters = "{}"
    @State private var fetched: JSONValue?
    var fields: [JSONValue] { source["credential_fields"].array }
    var body: some View {
        Form {
            Section("Source") {
                Text(source["description"].text.isEmpty ? source["limitations"].text : source["description"].text).font(.subheadline)
                LabeledContent("Adapter status", value: source["status"].text)
                Text(source["limitations"].text).font(.caption).foregroundStyle(.secondary)
                if let url = URL(string: source["docs_url"].text), url.scheme == "https" { Link("Provider documentation ↗", destination: url) }
                if let url = URL(string: source["terms_url"].text), url.scheme == "https" { Link("Review provider terms ↗", destination: url) }
            }
            Section("Your credentials") {
                if fields.isEmpty { Text("No API key is required for this public endpoint.").font(.subheadline).foregroundStyle(.secondary) }
                ForEach(fields, id: \.self) { field in
                    let name = field["name"].text.isEmpty ? field.text : field["name"].text
                    let label = field["label"].text.isEmpty ? name : field["label"].text
                    if field["secret"].isNull || field["secret"].flag {
                        SecureField(label, text: Binding(get: { credentials[name] ?? "" }, set: { credentials[name] = $0 })).textInputAutocapitalization(.never).autocorrectionDisabled()
                    } else {
                        TextField(label, text: Binding(get: { credentials[name] ?? "" }, set: { credentials[name] = $0 })).textInputAutocapitalization(.never).autocorrectionDisabled()
                    }
                }
                Toggle("My terms permit personal research, local storage, and display to me", isOn: $permitted)
                Text("Redistribution remains disabled. Free API keys must be your own. Keys are encrypted on the service and not returned to this app.").font(.caption).foregroundStyle(.secondary)
                Button(saved ? "Connection saved ✓" : "Save connection") { Task { await save() } }.disabled(!permitted || busy)
            }
            if source["status"].text == "implemented" || workspace.sourceID(source) == "custom_rest" {
                Section("Fetch a data snapshot") {
                    TextEditor(text: $parameters).font(.caption.monospaced()).frame(minHeight: 130).autocorrectionDisabled().textInputAutocapitalization(.never)
                    Button("Fetch and store") { Task { await fetch() } }.disabled(busy)
                    if let fetched { JSONOutput(value: fetched) }
                }
            } else {
                Section { Text("This source is cataloged for configuration or manual use; no ingestion adapter is available yet.").font(.caption).foregroundStyle(.orange) }
            }
        }.navigationTitle(workspace.sourceName(source)).navigationBarTitleDisplayMode(.inline)
        .onAppear { parameters = source["sample_params"].isNull ? "{}" : source["sample_params"].pretty }
    }
    func save() async {
        busy = true; defer { busy = false }
        do {
            _ = try await workspace.request("/api/connections", body: .object(["source_id": .string(workspace.sourceID(source)), "credentials": .object(credentials.mapValues { .string($0) }), "entitlement": .object(["personal_use": .bool(true), "storage": .bool(true), "display": .bool(true), "redistribution": .bool(false)])]))
            credentials = [:]; saved = true; await workspace.refresh()
        } catch { workspace.error = error.localizedDescription }
    }
    func fetch() async {
        busy = true; defer { busy = false }
        do {
            let params = try JSONDecoder().decode(JSONValue.self, from: Data(parameters.utf8))
            guard case .object = params else { throw WorkspaceError.message("Request parameters must be a JSON object.") }
            fetched = try await workspace.request("/api/data/fetch", body: .object(["source_id": .string(workspace.sourceID(source)), "params": params]))
        } catch { workspace.error = error.localizedDescription }
    }
}

struct ResearchView: View {
    @EnvironmentObject var workspace: Workspace
    @State private var method = "pricing"
    @State private var parameters = ResearchView.templates["pricing"]!
    @State private var result: JSONValue?
    @State private var busy = false
    static let methods = [("pricing", "Black–Scholes"), ("binomial", "Binomial tree"), ("monte_carlo", "Monte Carlo"), ("implied_vol", "Implied volatility"), ("risk", "Historical risk"), ("portfolio", "Portfolio allocation"), ("backtest", "Strategy backtest"), ("factor", "Factor regression"), ("event_study", "Event study"), ("walk_forward", "Walk-forward validation")]
    static let templates: [String: String] = [
        "pricing": "{\n  \"spot\": 100, \"strike\": 100,\n  \"rate\": 0.05, \"dividend\": 0,\n  \"volatility\": 0.2, \"maturity\": 1,\n  \"option\": \"call\"\n}",
        "binomial": "{\n  \"spot\": 100, \"strike\": 100,\n  \"rate\": 0.05, \"dividend\": 0,\n  \"volatility\": 0.2, \"maturity\": 1,\n  \"option\": \"put\",\n  \"steps\": 500, \"american\": true\n}",
        "monte_carlo": "{\n  \"spot\": 100, \"strike\": 100,\n  \"rate\": 0.05, \"dividend\": 0,\n  \"volatility\": 0.2, \"maturity\": 1,\n  \"option\": \"call\",\n  \"paths\": 100000, \"seed\": 42\n}",
        "implied_vol": "{\n  \"spot\": 100, \"strike\": 100,\n  \"rate\": 0.05, \"dividend\": 0,\n  \"maturity\": 1, \"option\": \"call\",\n  \"price\": 10.45058357\n}",
        "risk": "{\n  \"returns\": [],\n  \"confidence\": 0.95,\n  \"periods_per_year\": 252\n}",
        "portfolio": "{\n  \"returns\": [],\n  \"method\": \"minimum_variance\",\n  \"shrinkage\": 0.1,\n  \"periods_per_year\": 252\n}",
        "backtest": "{\n  \"prices\": [],\n  \"fast\": 5, \"slow\": 20,\n  \"commission_bps\": 1,\n  \"slippage_bps\": 1,\n  \"initial_cash\": 100000,\n  \"periods_per_year\": 252\n}",
        "factor": "{\n  \"x\": [],\n  \"y\": []\n}",
        "event_study": "{\n  \"abnormal_returns\": [],\n  \"event_offset\": 1,\n  \"confidence\": 0.95\n}",
        "walk_forward": "{\n  \"prices\": [],\n  \"train_size\": 120, \"test_size\": 30,\n  \"fast_windows\": [5, 10],\n  \"slow_windows\": [20, 40],\n  \"commission_bps\": 1,\n  \"slippage_bps\": 1,\n  \"initial_cash\": 100000,\n  \"periods_per_year\": 252\n}"
    ]
    var body: some View {
        NavigationStack {
            Form {
                Section("Method") {
                    Picker("Numerical method", selection: $method) { ForEach(Self.methods, id: \.0) { Text($0.1).tag($0.0) } }
                    Text("All calculations run on the service’s C++ engine. The same parameters and results are retained in the experiment registry.").font(.caption).foregroundStyle(.secondary)
                }
                Section("Explicit inputs · JSON") {
                    TextEditor(text: $parameters).font(.system(.caption, design: .monospaced)).frame(minHeight: 220).autocorrectionDisabled().textInputAutocapitalization(.never)
                    if ["risk", "portfolio", "backtest", "factor", "event_study", "walk_forward"].contains(method) { Text("Add your observations to the empty arrays. No market data are supplied by this template. Portfolio rows are dates; columns are synchronized assets. Event-study rows are events, columns are relative offsets, and event_offset marks the event column.").font(.caption).foregroundStyle(.secondary) }
                    Button { Task { await run() } } label: { HStack { Text(busy ? "Running…" : "Run and save experiment"); Spacer(); Image(systemName: "arrow.up.right") } }.disabled(busy)
                }
                if let result { Section("Numerical result & receipt") { JSONOutput(value: result) } }
            }.navigationTitle("Research lab").onChange(of: method) { _, value in parameters = Self.templates[value] ?? "{}"; result = nil }
        }
    }
    func run() async {
        busy = true; defer { busy = false }
        do {
            let params = try JSONDecoder().decode(JSONValue.self, from: Data(parameters.utf8))
            guard case .object = params else { throw WorkspaceError.message("Parameters must be a JSON object.") }
            result = try await workspace.request("/api/research/run", body: .object(["method": .string(method), "params": params]))
            await workspace.refresh()
        } catch { workspace.error = error.localizedDescription }
    }
}

struct ExperimentsView: View {
    @EnvironmentObject var workspace: Workspace
    var body: some View {
        NavigationStack {
            List(workspace.experiments, id: \.self) { experiment in
                NavigationLink { ExperimentView(experiment: experiment) } label: {
                    VStack(alignment: .leading, spacing: 5) {
                        Text(experiment["method"].text.replacingOccurrences(of: "_", with: " ").capitalized).font(.headline)
                        Text(experiment["id"].text.prefix(18)).font(.caption.monospaced()).foregroundStyle(.mint)
                        Text(experiment["created_at"].text).font(.caption2).foregroundStyle(.secondary)
                    }
                }
            }.navigationTitle("Experiments").refreshable { await workspace.refresh() }
            .overlay { if workspace.experiments.isEmpty { ContentUnavailableView("No research runs", systemImage: "list.bullet.rectangle", description: Text("Run a method in the Research tab to create a saved experiment.")) } }
        }
    }
}

struct ExperimentView: View {
    @EnvironmentObject var workspace: Workspace
    let experiment: JSONValue
    @State private var detail: JSONValue?
    var body: some View {
        ScrollView { JSONOutput(value: detail ?? experiment).padding() }
            .navigationTitle("Run receipt").navigationBarTitleDisplayMode(.inline)
            .task {
                do { detail = try await workspace.request("/api/experiments/" + experiment["id"].text) }
                catch { workspace.error = error.localizedDescription }
            }
    }
}

struct SettingsView: View {
    @EnvironmentObject var workspace: Workspace
    @State private var saving = false
    var body: some View {
        NavigationStack {
            Form {
                Section("Research service") {
                    TextField("HTTPS service URL", text: $workspace.endpoint).keyboardType(.URL).textInputAutocapitalization(.never).autocorrectionDisabled()
                    SecureField("Bearer token", text: $workspace.token).textInputAutocapitalization(.never).autocorrectionDisabled()
                    Text("The token is stored in this device’s Keychain. Obtain it from the QuantLab2 terminal; do not place it in the service URL.").font(.caption).foregroundStyle(.secondary)
                    Button(saving ? "Connecting…" : "Save and connect") { Task { await save() } }.disabled(saving)
                }
                Section("Simulator and physical device") {
                    Text("This service release uses Windows credential protection. The iOS Simulator can use 127.0.0.1 on its Mac when that port is forwarded securely to your Windows service. A physical iPhone cannot reach the Windows host through its own loopback address.").font(.subheadline)
                    Text("For a physical device, deploy a properly authenticated HTTPS gateway on a private network or VPN. The local QuantLab2 service binds to loopback by default; it is not a remotely hardened hosted service.").font(.caption).foregroundStyle(.secondary)
                }
                Section("Source setup") {
                    Text("Use the Data tab to add provider credentials, including free-tier API keys. Source status distinguishes implemented adapters from manual and candidate integrations.").font(.subheadline).foregroundStyle(.secondary)
                }
                Section { Text("QuantLab2 · 0.1\nLocal research workstation client").font(.caption.monospaced()).foregroundStyle(.secondary) }
            }.navigationTitle("Settings")
        }
    }
    func save() async {
        saving = true; defer { saving = false }
        do { try workspace.saveSettings(); await workspace.refresh() }
        catch { workspace.error = error.localizedDescription }
    }
}

struct JSONOutput: View {
    let value: JSONValue
    var body: some View {
        Text(value.pretty).font(.system(.caption, design: .monospaced)).textSelection(.enabled).frame(maxWidth: .infinity, alignment: .leading)
    }
}
