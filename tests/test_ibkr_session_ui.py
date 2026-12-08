"""Render the session checklist with synthetic Gateway and custom-feed states."""
import json
from html.parser import HTMLParser
from pathlib import Path
import shutil
import subprocess
import unittest


ROOT = Path(__file__).resolve().parents[1]
GATEWAY_DOCS = "https://www.interactivebrokers.com/docs/web-api/authentication/cpgw/installation-authentication"
GATEWAY_LOGIN = "https://localhost:5000/"
FEED_LOGIN = "https://example.com/login"


class EntryHTML(HTMLParser):
    def __init__(self, markup):
        super().__init__()
        self.links = []
        self.buttons = []
        self.tags = []
        self.text = []
        self.feed(markup)

    def handle_starttag(self, tag, attributes):
        self.tags.append(tag)
        attributes = dict(attributes)
        if tag == "a":
            self.links.append(attributes.get("href"))
        if tag == "button":
            self.buttons.append(attributes)

    def handle_data(self, value):
        self.text.append(value)


@unittest.skipUnless(shutil.which("node"), "Node.js is required to execute the web renderer")
class IBKRSessionUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Execute the shipped rendering functions; no browser or provider is used.
        source = (ROOT / "web/app.js").read_text(encoding="utf-8")
        helpers = []
        for name in ("escape", "when", "chip", "button", "isSessionReady"):
            helpers.append(next(line.strip() for line in source.splitlines()
                                if line.strip().startswith("const " + name + "=")
                                or line.strip().startswith("const " + name + " =")))
        functions = []
        for name, following in (("sessionLoginURL", "ensureSessionSetup"),
                                ("sessionEntryHTML", "renderSessionSetup")):
            start = source.index("  function " + name + "(")
            end = source.index("  function " + following + "(", start)
            functions.append(source[start:end])
        cls.renderer = "\n".join(helpers + functions)

    def render(self, entries):
        script = r'''
const vm = require('node:vm');
const fs = require('node:fs');
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const catalog = {
  ibkr_gateway: {credential_fields: [], docs_url: input.docs},
  custom_rest: {credential_fields: []}
};
const context = vm.createContext({URL, sourceById: id => catalog[id]});
vm.runInContext(input.renderer + '\n globalThis.render = sessionEntryHTML;', context);
process.stdout.write(JSON.stringify(input.entries.map(entry => context.render(entry))));
'''
        result = subprocess.run([shutil.which("node"), "-e", script],
                                input=json.dumps({"renderer": self.renderer, "entries": entries,
                                                  "docs": GATEWAY_DOCS}),
                                capture_output=True, text=True, encoding="utf-8", timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        return [EntryHTML(markup) for markup in json.loads(result.stdout)]

    @staticmethod
    def gateway(status, **changes):
        return {"source_id": "ibkr_gateway", "name": "IBKR Client Portal Gateway",
                "auth_kind": "browser_session", "status": status,
                "login_url": GATEWAY_LOGIN, **changes}

    def test_unreachable_unverified_or_unconfigured_gateway_offers_setup_not_signin(self):
        statuses = ("unavailable", "needs_setup", "not_checked", "session_unknown", "missing_credentials")
        rendered = self.render([self.gateway(status) for status in statuses])
        for status, entry in zip(statuses, rendered):
            with self.subTest(status=status):
                self.assertNotIn(GATEWAY_LOGIN, entry.links)
                self.assertIn(GATEWAY_DOCS, entry.links)
                self.assertTrue(any(button.get("data-session-connect") == "ibkr_gateway"
                                    for button in entry.buttons))
                self.assertFalse(any("data-session-confirm" in button for button in entry.buttons))

    def test_reachable_gateway_needing_signin_opens_its_local_login(self):
        entry, = self.render([self.gateway("needs_signin")])
        self.assertIn(GATEWAY_LOGIN, entry.links)
        self.assertFalse(any("data-session-confirm" in button for button in entry.buttons))

    def test_authenticated_gateway_does_not_offer_another_login(self):
        entry, = self.render([self.gateway("session_ready", message="SSO only; market-data permissions require a separate check.")])
        self.assertNotIn(GATEWAY_LOGIN, entry.links)
        self.assertIn("SSO signed in", " ".join(entry.text))
        self.assertIn("market-data permissions", " ".join(entry.text))

    def test_custom_feed_keeps_its_login_and_manual_confirmation(self):
        entries = [{"source_id": "custom_rest", "auth_kind": "browser_session",
                    "status": status, "login_url": FEED_LOGIN}
                   for status in ("needs_signin", "not_checked", "session_unknown")]
        for entry in self.render(entries):
            self.assertIn(FEED_LOGIN, entry.links)
            self.assertTrue(any(button.get("data-session-confirm") == "custom_rest"
                                for button in entry.buttons))

    def test_invalid_or_credential_bearing_signin_urls_are_not_links(self):
        entries = [{"source_id": "custom_rest", "auth_kind": "browser_session",
                    "status": "needs_signin", "login_url": url}
                   for url in ("javascript:alert(1)", "http://example.com/login",
                               "https://user:password@example.com/login")]
        for entry in self.render(entries):
            self.assertEqual(entry.links, [])

    def test_provider_text_is_escaped_in_checklist(self):
        text = '<script>alert("provider")</script>'
        entry, = self.render([self.gateway("unavailable", name=text, instructions=text)])
        self.assertNotIn("script", entry.tags)
        self.assertIn(text, " ".join(entry.text))


if __name__ == "__main__":
    unittest.main()
