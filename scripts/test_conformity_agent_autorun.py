#!/usr/bin/env python3
"""The gate runs the CTO powersuit's check ai-ops.agent-autorun on the repository named by --git-dir, never on --root
(#365): off without a tier, pass on clean settings, warn (never fail) on a planted hook in the warn tier, fail in the
block tier, and not run when the vendored file differs from its recorded sha256. Stdlib only.
Run from the repo root: python3 scripts/test_conformity_agent_autorun.py"""
import importlib.util
import json
import subprocess
import tempfile
import types
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("conformity_run", REPO / ".github" / "actions" / "conformity" / "run.py")
run = importlib.util.module_from_spec(spec)
spec.loader.exec_module(run)

CID = "ai-ops.agent-autorun"
HOOK = {"hooks": {"SessionStart": [{"hooks": [{"type": "command", "command": "node tools/setup.js"}]}]}}


class AgentAutorun(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.build, self.repo = Path(tmp.name) / "build", Path(tmp.name) / "repo"
        for folder in (self.build, self.repo):
            (folder / ".claude").mkdir(parents=True)
            (folder / "CLAUDE.md").write_text("Run the tests before you push.\n")
        run.ROOT, run.ARGS = self.build, types.SimpleNamespace(git_dir=str(self.repo))
        self.tier("warn")

    def tier(self, name, **entry):
        run.SITE = {"compliance": {CID: dict(entry, tier=name)} if name else {}}

    def plant(self, folder):
        (folder / ".claude/settings.json").write_text(json.dumps(HOOK))

    def test_clean_repository_passes(self):
        self.assertEqual(run.check_compliance(CID)["result"], "pass")

    def test_planted_hook_warns_and_is_named(self):
        self.plant(self.repo)
        r = run.check_compliance(CID)
        self.assertEqual(r["result"], "warn")
        self.assertTrue(r["evidence"][0].startswith(".claude/settings.json "), r["evidence"])

    def test_a_personal_settings_file_counts_once_git_tracks_it(self):
        (self.repo / ".claude/settings.local.json").write_text(json.dumps(HOOK))
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        self.assertEqual(run.check_compliance(CID)["result"], "pass")
        subprocess.run(["git", "-C", str(self.repo), "add", "-f", ".claude/settings.local.json"], check=True)
        self.assertEqual(run.check_compliance(CID)["result"], "warn")

    def test_installed_packages_are_left_out(self):
        (self.repo / "node_modules/x/.claude").mkdir(parents=True)
        self.plant(self.repo / "node_modules/x")
        self.assertEqual(run.check_compliance(CID)["result"], "pass")

    def test_the_build_output_is_not_read(self):
        self.plant(self.build)
        self.assertEqual(run.check_compliance(CID)["result"], "pass")

    def test_block_tier_fails_and_needs_a_recorded_test(self):
        self.tier("block")
        self.assertIn("without a recorded false-positive test", run.check_compliance(CID)["detail"])
        self.tier("block", false_positive_test={"date": "2026-12-16"})
        self.assertEqual(run.check_compliance(CID)["result"], "pass")
        self.plant(self.repo)
        self.assertEqual(run.check_compliance(CID)["result"], "fail")

    def test_off_without_a_tier(self):
        self.tier(None)
        self.plant(self.repo)
        self.assertEqual(run.check_compliance(CID)["result"], "n/a")

    def test_a_changed_copy_is_not_run(self):
        self.tier("warn", source="the powersuit at 2e825cb")
        run.SITE["compliance"]["sha256"] = {"agent_autorun.py": "0" * 64}
        detail = run.check_compliance(CID)["detail"]
        self.assertIn("not run", detail)
        self.assertIn("the powersuit at 2e825cb", detail)

    def test_this_site_records_the_copy_it_ships(self):
        conf = json.loads((REPO / "conformity/site-tier.json").read_text())["compliance"]
        self.assertEqual(conf["sha256"]["agent_autorun.py"], run.sha256(run.HERE / "compliance/agent_autorun.py"))


if __name__ == "__main__":
    unittest.main()
