"""Switching to and deleting saved accounts. Fake HOME, no network.

Run: python3 -m unittest discover -s tests -v
"""
import contextlib
import io
import tempfile
import types
import unittest
from pathlib import Path

from test_auto import load_acct


class AccountsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        home = Path(self.tmp.name)
        (home / ".claude" / "accounts").mkdir(parents=True)
        self.m = m = load_acct(home)
        for i, (n, exp) in enumerate([("a@x.com", 9e15), ("old@x.com", 1)]):
            prof = {"claudeAiOauth": {"accessToken": f"at{i}", "refreshToken": f"rt{i}", "expiresAt": exp},
                    "oauthAccount": {"accountUuid": f"u{i}", "emailAddress": n}}
            m.write_atomic(m.STORE / f"{n}.json", prof)
            if i == 0:
                m.write_atomic(m.CREDS, {"claudeAiOauth": prof["claudeAiOauth"]})
                m.write_atomic(m.GLOBAL, {"oauthAccount": prof["oauthAccount"]})
        self.error = None
        self.state = "none"
        self.released = []
        m.token_account = lambda oauth: {"accountUuid": "u" + oauth["accessToken"][2]}
        m.status_module = lambda: types.SimpleNamespace(
            session_state=lambda n: self.state, release=self.released.append, refresh_saved=self.refresh)

    def refresh(self, name):
        if self.error:
            return None, self.error
        p = self.m.STORE / f"{name}.json"
        prof = self.m.load(p)
        prof["claudeAiOauth"].update(accessToken="at1new", expiresAt=9e15)
        self.m.write_atomic(p, prof)
        return prof["claudeAiOauth"], None

    def live(self):
        return self.m.load(self.m.CREDS)["claudeAiOauth"]["accessToken"]

    def quiet(self, fn, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            fn(*args)
        return out.getvalue()

    def test_dead_login_is_never_made_live(self):
        self.error = "login expired/revoked (log in again, then claude-acct save)"
        with self.assertRaises(SystemExit) as e:
            self.quiet(self.m.use, "old@x.com")
        self.assertIn("nothing was switched", str(e.exception))
        self.assertEqual(self.live(), "at0")

    def test_expired_token_is_renewed_before_the_switch(self):
        out = self.quiet(self.m.use, "old@x.com")
        self.assertEqual(self.live(), "at1new")
        self.assertIn("/fork", out)

    def test_network_trouble_does_not_block_a_switch(self):
        self.error = "refresh failed (URLError)"
        self.quiet(self.m.use, "old@x.com")
        self.assertEqual(self.live(), "at1")

    def test_remove_cleans_settings_and_keeps_a_backup(self):
        c = self.m.conf()
        c.update(disabled=["old@x.com"], thresholds={"old@x.com": 98, "a@x.com": 90},
                 maps={"/p": "old@x.com", "/q": "a@x.com"})
        self.m.save_conf(c)
        self.state = "idle"
        self.quiet(self.m.remove, "old@x.com")
        self.assertEqual(list(self.m.profiles()), ["a@x.com"])
        c = self.m.conf()
        self.assertEqual((c["disabled"], c["thresholds"], c["maps"]), ([], {"a@x.com": 90}, {"/q": "a@x.com"}))
        self.assertEqual(self.released, ["old@x.com"])
        self.assertEqual(len(list((self.m.STORE / ".backup").glob("old@x.com.*.json"))), 1)

    def test_account_in_use_is_not_removed(self):
        with self.assertRaises(SystemExit):
            self.quiet(self.m.remove, "a@x.com")
        self.assertIn("a@x.com", self.m.profiles())


if __name__ == "__main__":
    unittest.main()
