import Foundation
import Security
import SwiftUI

enum JSONValue: Codable, Hashable {
    case object([String: JSONValue]), array([JSONValue]), string(String), number(Double), bool(Bool), null
    init(from decoder: Decoder) throws {
        let c = try decoder.singleValueContainer()
        if c.decodeNil() { self = .null }
        else if let b = try? c.decode(Bool.self) { self = .bool(b) }
        else if let n = try? c.decode(Double.self) { self = .number(n) }
        else if let s = try? c.decode(String.self) { self = .string(s) }
        else if let a = try? c.decode([JSONValue].self) { self = .array(a) }
        else { self = .object(try c.decode([String: JSONValue].self)) }
    }
    func encode(to encoder: Encoder) throws {
        var c = encoder.singleValueContainer()
        switch self {
        case .object(let o): try c.encode(o)
        case .array(let a): try c.encode(a)
        case .string(let s): try c.encode(s)
        case .number(let n): try c.encode(n)
        case .bool(let b): try c.encode(b)
        case .null: try c.encodeNil()
        }
    }
    subscript(_ key: String) -> JSONValue { if case .object(let o) = self { return o[key] ?? .null }; return .null }
    var text: String {
        switch self {
        case .string(let s): return s
        case .number(let n): return n.formatted(.number.precision(.significantDigits(1...8)))
        case .bool(let b): return b ? "true" : "false"
        default: return ""
        }
    }
    var array: [JSONValue] { if case .array(let a) = self { return a }; return [] }
    var object: [String: JSONValue] { if case .object(let o) = self { return o }; return [:] }
    var flag: Bool { if case .bool(let b) = self { return b }; return false }
    var isNull: Bool { if case .null = self { return true }; return false }
    var pretty: String {
        let encoder = JSONEncoder(); encoder.outputFormatting = [.prettyPrinted, .sortedKeys, .withoutEscapingSlashes]
        return (try? String(data: encoder.encode(self), encoding: .utf8)) ?? "{}"
    }
    func rows(keys: [String]) -> [JSONValue] {
        if case .array(let a) = self { return a }
        for key in keys { if case .array(let a) = self[key] { return a } }
        return []
    }
}

enum TokenVault {
    static let service = "com.quantlab2.research.api-token"
    static func read() -> String {
        let query: [String: Any] = [kSecClass as String: kSecClassGenericPassword, kSecAttrService as String: service, kSecAttrAccount as String: "workspace", kSecReturnData as String: true, kSecMatchLimit as String: kSecMatchLimitOne]
        var item: CFTypeRef?
        guard SecItemCopyMatching(query as CFDictionary, &item) == errSecSuccess, let data = item as? Data else { return "" }
        return String(data: data, encoding: .utf8) ?? ""
    }
    static func save(_ token: String) throws {
        let query: [String: Any] = [kSecClass as String: kSecClassGenericPassword, kSecAttrService as String: service, kSecAttrAccount as String: "workspace"]
        SecItemDelete(query as CFDictionary)
        if token.isEmpty { return }
        var attributes = query
        attributes[kSecValueData as String] = Data(token.utf8)
        attributes[kSecAttrAccessible as String] = kSecAttrAccessibleWhenUnlockedThisDeviceOnly
        let status = SecItemAdd(attributes as CFDictionary, nil)
        guard status == errSecSuccess else { throw WorkspaceError.message("Could not save token to Keychain (\(status)).") }
    }
}

enum WorkspaceError: LocalizedError {
    case message(String)
    var errorDescription: String? { switch self { case .message(let s): return s } }
}

/// Never replay authenticated requests or provider credential bodies at a redirect target.
/// The user must configure the final service URL explicitly, including for same-origin redirects.
private final class NoRedirectDelegate: NSObject, URLSessionTaskDelegate {
    func urlSession(
        _ session: URLSession,
        task: URLSessionTask,
        willPerformHTTPRedirection response: HTTPURLResponse,
        newRequest request: URLRequest,
        completionHandler: @escaping (URLRequest?) -> Void
    ) {
        completionHandler(nil)
    }
}

@MainActor
final class Workspace: ObservableObject {
    @Published var endpoint = UserDefaults.standard.string(forKey: "workspace.endpoint") ?? "http://127.0.0.1:8765"
    @Published var token = TokenVault.read()
    @Published var health: JSONValue = .null
    @Published var sources: [JSONValue] = []
    @Published var experiments: [JSONValue] = []
    @Published var connections: [JSONValue] = []
    @Published var error: String?
    @Published var loading = false
    @Published var connected = false
    private let session: URLSession = {
        let config = URLSessionConfiguration.ephemeral
        config.timeoutIntervalForRequest = 45
        config.httpCookieAcceptPolicy = .never
        config.httpShouldSetCookies = false
        // URLSession retains its delegate for the session lifetime.
        return URLSession(configuration: config, delegate: NoRedirectDelegate(), delegateQueue: nil)
    }()

    func request(_ path: String, body: JSONValue? = nil) async throws -> JSONValue {
        guard let base = URL(string: endpoint.trimmingCharacters(in: .whitespacesAndNewlines)), let host = base.host, ["https", "http"].contains(base.scheme?.lowercased() ?? ""), base.user == nil, base.password == nil else { throw WorkspaceError.message("Enter a valid service URL without credentials.") }
        let local = ["localhost", "127.0.0.1", "::1"].contains(host)
        guard base.scheme == "https" || local else { throw WorkspaceError.message("Use HTTPS for a remote service. Plain HTTP is permitted only on the simulator loopback interface.") }
        guard !token.isEmpty else { throw WorkspaceError.message("Add your API bearer token in Settings. Obtain it from the QuantLab2 terminal.") }
        guard let url = URL(string: path, relativeTo: base)?.absoluteURL else { throw WorkspaceError.message("Invalid API path.") }
        var request = URLRequest(url: url)
        request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        request.setValue("application/json", forHTTPHeaderField: "Accept")
        if let body {
            request.httpMethod = "POST"
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
            request.httpBody = try JSONEncoder().encode(body)
        }
        let (data, response) = try await session.data(for: request)
        guard let http = response as? HTTPURLResponse else { throw WorkspaceError.message("The service returned an invalid response.") }
        guard !(300...399).contains(http.statusCode) else { throw WorkspaceError.message("Service redirects are disabled to protect credentials. Enter the final service URL in Settings.") }
        let result = try JSONDecoder().decode(JSONValue.self, from: data)
        guard (200...299).contains(http.statusCode) else { throw WorkspaceError.message(result["error"].text.isEmpty ? "Service request failed (\(http.statusCode))." : result["error"].text) }
        return result
    }
    func refresh() async {
        loading = true; error = nil
        defer { loading = false }
        do {
            health = try await request("/api/health")
            connected = true
            let catalog = try await request("/api/catalog")
            sources = catalog.rows(keys: ["catalog", "sources", "items"])
            let runs = try await request("/api/experiments")
            experiments = runs.rows(keys: ["experiments", "items"])
            let conn = try await request("/api/connections")
            connections = conn.rows(keys: ["connections", "items"])
        } catch { connected = false; self.error = error.localizedDescription }
    }
    func saveSettings() throws {
        try TokenVault.save(token)
        UserDefaults.standard.set(endpoint, forKey: "workspace.endpoint")
    }
    func sourceID(_ source: JSONValue) -> String { source["id"].text.isEmpty ? source["source_id"].text : source["id"].text }
    func sourceName(_ source: JSONValue) -> String { source["name"].text.isEmpty ? sourceID(source) : source["name"].text }
    func isConnected(_ source: JSONValue) -> Bool { connections.contains { $0["source_id"].text == sourceID(source) } }
}
