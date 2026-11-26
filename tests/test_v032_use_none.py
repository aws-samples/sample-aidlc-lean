"""Tests for AI-DLC Lean 0.3.2: `use --none`, a clone's explicit choice of no active intent.

Without an active.json a clone takes the only intent folder as its active intent. So a branch cut from a main that
holds one unreleased intent (such as a run that works without stages) was gated by that intent's approvals, and its
verify and session records were filed under it. After `use --none` the clone works with no intent, as standard mode allows; `use <intent>`
and `new` end that, and regulated mode refuses it.

Run: python3 -m unittest discover -s tests -v
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_aidlc_lean import SUMMARY, Base  # noqa: E402

BRANCH = "ai/alice/PAY-3-coupon"
NONE_LINE = "No active intent: this clone is set to work without one. Code changes need no stage approvals"
INTENT_COMMAND = re.compile(r"\b(use|new)\b")


class UseNone(Base):
    def clone_main(self):
        """Commit everything and go on in a fresh clone, on a run branch: no .aidlc-lean/, so no active.json."""
        self.commit_all("main")
        clone = os.path.realpath(tempfile.mkdtemp(prefix="lean-clone-"))
        self.addCleanup(shutil.rmtree, clone, True)
        p = subprocess.run(["git", "clone", "-q", self.dir, clone], capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.dir = clone
        self.sh(["git", "checkout", "-q", "-b", BRANCH])

    def test_none_beats_the_only_intent_folder(self):
        self.intent("pay-1-refunds")  # unreleased, its requirements not approved
        self.clone_main()
        r = self.write("src/coupon.py")
        self.assertEqual(r.returncode, 2)
        self.assertIn("blocked (requirements)", r.stderr)
        self.ok("use", "--none")
        r = self.write("src/coupon.py")
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_none_twice_records_one_switch(self):
        i = self.intent()
        self.ok("use", "--none")
        records, state = len(self.events()), self.read(".aidlc-lean/active.json")
        self.ok("use", "--none")
        self.assertEqual(len(self.events()), records)
        self.assertEqual(self.read(".aidlc-lean/active.json"), state)
        self.assertEqual([(e["data"]["from"], e["data"]["to"]) for e in self.events("INTENT_SWITCHED")], [(i, None)])

    def test_the_audit_pack_shows_the_switch_to_no_intent(self):
        i = self.intent()
        self.ok("use", "--none")
        self.ok("audit", "pack", i)
        self.assertIn("from %s to (none)" % i, self.read(self.ipath(i, "audit.md")))

    def test_use_and_new_end_it(self):
        i = self.intent()
        self.ok("use", "--none")
        self.assertEqual(self.write("src/app.py").returncode, 0)
        self.ok("use", i)
        self.assertIn("blocked (requirements)", self.write("src/app.py").stderr)
        self.ok("use", "--none")
        j = self.intent("feature-y")
        self.assertIn("Active intent: aidlc-docs/%s " % j, self.ok("status").stdout)
        self.assertIn("blocked (requirements)", self.write("src/app.py").stderr)

    def test_commits_still_need_a_green_verify(self):
        self.cfg(checks=["true"])
        i = self.intent("pay-1-refunds")
        self.clone_main()
        self.ok("use", "--none")
        self.assertIn(NONE_LINE + "; commits need `python3 .kiro/aidlc-lean/aidlc_lean.py verify` green on the current "
                      "code.", self.ok("status").stdout)
        self.put("src/coupon.py", "x = 1\n")
        r = self.bash("git add -A && git commit -m coupon")
        self.assertEqual(r.returncode, 2)
        self.assertIn("blocked (verify)", r.stderr)
        self.ok("verify")
        v = self.events("VERIFY")[-1]
        self.assertEqual((v["intent"], v["data"]["branch"], v["data"]["ok"]), (None, BRANCH, True))
        self.assertFalse(self.exists(self.ipath(i, SUMMARY)))  # the old intent's records stay as main has them
        self.assertEqual(self.bash("git add -A && git commit -m coupon").returncode, 0)

    def test_status_and_session_start_name_no_intent_command(self):
        self.intent("pay-1-refunds")
        self.intent("pay-2-invoices")
        self.clone_main()
        self.assertRegex(self.ok("status").stdout, INTENT_COMMAND)  # "Intents: ... Use `... use <intent>`."
        self.ok("use", "--none")
        for out in (self.ok("status").stdout, self.hook("SessionStart", {}).stdout):
            self.assertIn(NONE_LINE + ".", out)  # no checks configured, so no verify to name
            self.assertNotRegex(out, INTENT_COMMAND)

    def test_a_none_choice_opens_nothing_once_the_repo_is_regulated(self):
        self.intent()
        self.ok("use", "--none")
        self.cfg(regulated=True)
        self.assertIn("blocked (intent)", self.write("src/app.py").stderr)
        status = self.ok("status").stdout
        self.assertNotIn(NONE_LINE, status)
        self.assertIn("use <intent>", status)


class UseNoneRegulated(Base):
    flags = ["--regulated"]

    def test_regulated_mode_refuses_it(self):
        p = self.tool("use", "--none")
        self.assertEqual(p.returncode, 1)
        self.assertIn("regulated mode", p.stdout)
        self.assertEqual(self.events("INTENT_SWITCHED"), [])
        self.assertIn("blocked (intent)", self.write("src/app.py").stderr)


if __name__ == "__main__":
    unittest.main()
