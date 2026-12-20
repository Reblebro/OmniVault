"""Integration fixture: real Chromium and Yubico server, VIRTUAL authenticator only.

Never point this at a remote URL, existing browser profile, or a user database.
The iOS system importer and KeePassXC browser extension are separate acceptance gates.
"""
import argparse
import base64
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
from pathlib import Path
import secrets
import subprocess
import tempfile
from threading import Thread

from fido2.server import Fido2Server
from fido2.webauthn import PublicKeyCredentialRpEntity, PublicKeyCredentialUserEntity
from playwright.sync_api import sync_playwright
from pykeepass import PyKeePass

from receive import build_database, publish_database, unpack
from test_receive import envelope, fixture


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != "/":
            self.send_error(404)
            return
        page = b"<!doctype html><title>Disposable passkey account</title>"
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(page)))
        self.end_headers()
        self.wfile.write(page)

    def log_message(self, *_):
        pass


@contextmanager
def local_origin():
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as http:
        worker = Thread(target=http.serve_forever, daemon=True)
        worker.start()
        try:
            yield f"http://localhost:{http.server_port}"
        finally:
            http.shutdown()
            worker.join()


async_create = """async options => {
  const key = await navigator.credentials.create({
    publicKey: PublicKeyCredential.parseCreationOptionsFromJSON(options)
  });
  return key.toJSON();
}"""
async_get = """async options => {
  const key = await navigator.credentials.get({
    publicKey: PublicKeyCredential.parseRequestOptionsFromJSON(options)
  });
  return key.toJSON();
}"""


def open_browser(chromium, binary, origin):
    browser = chromium.launch(executable_path=binary, headless=True, args=[
        "--disable-background-networking", "--disable-component-update",
        "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE localhost"
    ])
    page = browser.new_page()
    cdp = page.context.new_cdp_session(page)
    cdp.send("WebAuthn.enable")
    authenticator = cdp.send("WebAuthn.addVirtualAuthenticator", {"options": {
        "protocol": "ctap2", "transport": "internal", "hasResidentKey": True,
        "hasUserVerification": True, "isUserVerified": True,
        "automaticPresenceSimulation": True, "defaultBackupEligibility": True,
        "defaultBackupState": True,
    }})["authenticatorId"]
    page.goto(origin)
    return browser, page, cdp, authenticator


def run(chromium_binary, keepass_cli):
    with tempfile.TemporaryDirectory(prefix="ov-browser-only-") as folder, local_origin() as origin:
        verifier = Fido2Server(PublicKeyCredentialRpEntity(name="OmniVault test", id="localhost"),
                               verify_origin=lambda value: value == origin,
                               verify_top_origin=lambda value: value == origin)
        options, state = verifier.register_begin(
            PublicKeyCredentialUserEntity(name="fixture", display_name="Disposable account",
                                         id=secrets.token_bytes(32)),
            resident_key_requirement="required", user_verification="required")
        with sync_playwright() as playwright:
            browser, page, cdp, auth = open_browser(playwright.chromium, chromium_binary, origin)
            try:
                registration = page.evaluate(async_create, dict(options)["publicKey"])
                original = verifier.register_complete(state, registration).credential_data
                assert original is not None
                credentials = cdp.send("WebAuthn.getCredentials", {"authenticatorId": auth})["credentials"]
                assert len(credentials) == 1
                source = credentials[0]
                # Verify the original copy still works before closing its isolated profile.
                opts, st = verifier.authenticate_begin([original], user_verification="required")
                assert verifier.authenticate_complete(st, [original],
                    page.evaluate(async_get, dict(opts)["publicKey"])).credential_id == original.credential_id
            finally:
                browser.close()

            def decode(text):
                return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))

            record = unpack(*envelope(fixture(key=decode(source["privateKey"]),
                            credential_id=decode(source["credentialId"]),
                            handle=decode(source["userHandle"]))))
            path = Path(folder) / "imported.kdbx"
            password = secrets.token_hex(20)
            publish_database(path, build_database(record, password))
            if keepass_cli:
                result = subprocess.run([*keepass_cli, "show", "-q", "-a", "Title", str(path),
                                         "localhost"], input=password + "\n", capture_output=True,
                                         text=True, timeout=30, check=True)
                assert result.stdout.strip() == "localhost"
                print("PASS: independently opened the encrypted database in native KeePassXC")
            db = PyKeePass(io.BytesIO(path.read_bytes()), password=password)
            entry = db.entries[0]

            def prop(name):
                return entry.get_custom_property("KPEX_PASSKEY_" + name)

            browser, page, cdp, auth = open_browser(playwright.chromium, chromium_binary, origin)
            try:
                assert not cdp.send("WebAuthn.getCredentials", {"authenticatorId": auth})["credentials"]
                pem = prop("PRIVATE_KEY_PEM")
                der = "".join(line for line in pem.splitlines() if not line.startswith("-----"))
                cdp.send("WebAuthn.addCredential", {"authenticatorId": auth, "credential": {
                    "credentialId": base64.b64encode(decode(prop("CREDENTIAL_ID"))).decode(),
                    "userHandle": base64.b64encode(decode(prop("USER_HANDLE"))).decode(),
                    "rpId": prop("RELYING_PARTY"), "privateKey": der,
                    "isResidentCredential": True, "signCount": source["signCount"],
                    "backupEligibility": True, "backupState": True,
                }})
                opts, st = verifier.authenticate_begin([original], user_verification="required")
                restored = page.evaluate(async_get, dict(opts)["publicKey"])
                assert verifier.authenticate_complete(st, [original], restored).credential_id == original.credential_id
                _, fresh_state = verifier.authenticate_begin([original], user_verification="required")
                try:
                    verifier.authenticate_complete(fresh_state, [original], restored)
                except ValueError:
                    pass
                else:
                    raise AssertionError("The test verifier accepted a response to a different challenge.")
                print("PASS: real Chromium used the same registered passkey after encrypted import and restart (virtual device)")
            finally:
                browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--chromium", help="Stock Chromium path (optional with Playwright browser installed)")
    parser.add_argument("--keepass-cli", nargs="+")
    args = parser.parse_args()
    run(args.chromium, args.keepass_cli)
