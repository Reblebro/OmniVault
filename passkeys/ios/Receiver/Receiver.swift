import AuthenticationServices
import CryptoKit
import SwiftUI
import UniformTypeIdentifiers

@main
struct OmniVaultReceiver: App {
    var body: some Scene {
        WindowGroup { TransferView() }
    }
}

private struct TransferDocument: FileDocument {
    static var readableContentTypes: [UTType] { [.data] }
    let encrypted: Data
    init(_ encrypted: Data) { self.encrypted = encrypted }
    init(configuration: ReadConfiguration) throws {
        throw CocoaError(.fileReadUnsupportedScheme)
    }
    func fileWrapper(configuration: WriteConfiguration) throws -> FileWrapper {
        FileWrapper(regularFileWithContents: encrypted)
    }
}

private struct PasskeyRecord: Encodable {
    let rpId: String
    let credentialId: Data
    let userHandle: Data
    let userName: String
    let key: Data
}

private struct TransferView: View {
    @State private var pending: ASImportableCredential.Passkey?
    @State private var transferCode = ""
    @State private var encrypted: TransferDocument?
    @State private var exporting = false
    @State private var importing = false
    @State private var status = "Use Apple Passwords to send exactly one disposable test passkey."
    @Environment(\.scenePhase) private var scenePhase

    var body: some View {
        Form {
            Section("OmniVault Passkey Transfer • Preview") {
                Text(status)
                if let passkey = pending {
                    Text(passkey.relyingPartyIdentifier).textSelection(.disabled)
                    Text(passkey.userName).textSelection(.disabled)
                    SecureField("64-character code from your ThinkPad", text: $transferCode)
                        .textContentType(nil)
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled()
                    Button("Encrypt a copy for my ThinkPad") { seal(passkey) }
                    Button("Discard", role: .cancel) { clearPending() }
                }
            }
        }
        .onContinueUserActivity(ASCredentialExchangeActivity) { activity in
            guard !importing, !exporting else { return }
            clearPending()
            guard let token = activity.userInfo?[ASCredentialImportToken] as? UUID else {
                status = "No valid Apple Passwords transfer was received."
                return
            }
            importing = true
            Task { @MainActor in
                defer { importing = false }
                do {
                    let data = try await ASCredentialImportManager().importCredentials(token: token)
                    let items = data.accounts.flatMap(\.items).flatMap(\.credentials)
                    guard items.count == 1, case let .passkey(passkey) = items[0],
                          passkey.fido2Extensions == nil else {
                        status = "Nothing saved. Select one passkey without extra FIDO2 data."
                        return
                    }
                    guard scenePhase == .active else { return }
                    pending = passkey
                    status = "Confirm this is the test account you meant to copy."
                } catch {
                    status = "Apple’s transfer did not complete. Nothing was saved."
                }
            }
        }
        .onChange(of: scenePhase) { _, phase in
            if phase == .background { clearPending() }
        }
        .fileExporter(isPresented: $exporting, document: encrypted, contentType: .data,
                      defaultFilename: "OmniVault-transfer.ovpass") { result in
            encrypted = nil
            switch result {
            case .success: status = "Encrypted copy saved. The original wasn’t changed."
            case .failure: status = "No verified copy was saved."
            }
        }
        .onChange(of: exporting) { _, active in
            if !active { encrypted = nil }
        }
    }

    private func clearPending() {
        pending = nil
        transferCode = ""
    }

    private func seal(_ passkey: ASImportableCredential.Passkey) {
        defer { clearPending() }
        let hex = Array(transferCode.utf8)
        guard hex.count == 64,
              hex.allSatisfy({ (48...57).contains($0) || (97...102).contains($0) }) else {
            status = "Invalid code. Restart from Apple Passwords with a fresh transfer code."
            return
        }
        var key = Data()
        for i in stride(from: 0, to: hex.count, by: 2) {
            guard let byte = UInt8(String(decoding: hex[i..<i+2], as: UTF8.self), radix: 16) else { return }
            key.append(byte)
        }
        do {
            let record = PasskeyRecord(rpId: passkey.relyingPartyIdentifier,
                                       credentialId: passkey.credentialID,
                                       userHandle: passkey.userHandle,
                                       userName: passkey.userName, key: passkey.key)
            let prefix = Data("OVPASS01".utf8)
            let bytes = try JSONEncoder().encode(record)
            guard bytes.count <= 16_384,
                  let sealed = try AES.GCM.seal(bytes, using: SymmetricKey(data: key),
                                               authenticating: prefix).combined else {
                status = "Unsupported transfer. Nothing was saved."
                return
            }
            encrypted = TransferDocument(prefix + sealed)
            exporting = true
        } catch {
            status = "Could not encrypt the transfer. Nothing was saved."
        }
    }
}
