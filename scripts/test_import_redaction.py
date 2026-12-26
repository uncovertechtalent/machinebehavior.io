#!/usr/bin/env python3
"""import_vault_docs.py refuses to run without a usable VAULT_PRIVATE_USER, so the private user name is never
published by a silent miss; VAULT_PRIVATE_USER=- is the explicit opt-out. Stdlib only, writes only to a temp dir
(IMPORT_OUT), needs no vault. Run from the repo root: python3 scripts/test_import_redaction.py"""
import ast
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent / "import_vault_docs.py"


def run(env_extra, vault, out):
    env = dict(os.environ)
    env.pop("VAULT_PRIVATE_USER", None)
    env["VAULT_PRIVATE_TERMS"] = "-"  # the term guard has its own cases below; the user-name cases run past it
    env.update(env_extra)
    env["IMPORT_OUT"] = out
    return subprocess.run([sys.executable, str(SCRIPT), vault], env=env, capture_output=True, text=True)


class Guard(unittest.TestCase):
    def test_refuses_without_the_variable(self):
        # The guard fires before any vault access, so an empty vault path is enough to reach it.
        with tempfile.TemporaryDirectory() as vault, tempfile.TemporaryDirectory() as out:
            r = run({}, vault, out)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("VAULT_PRIVATE_USER", r.stderr)
            self.assertFalse((Path(out) / "sre").exists())  # stopped before any import work

    def test_refuses_a_placeholder_value(self):
        # A copy-pasted placeholder like "<name>" is non-empty but cannot be a login name, so it must not pass.
        with tempfile.TemporaryDirectory() as vault, tempfile.TemporaryDirectory() as out:
            r = run({"VAULT_PRIVATE_USER": "<name>"}, vault, out)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("login name", r.stderr)
            self.assertFalse((Path(out) / "sre").exists())

    def test_opt_out_clears_the_guard_and_reaches_the_vault(self):
        # VAULT_PRIVATE_USER=- clears the guard; the run then creates OUT/sre and stops on the empty fixture vault,
        # which pins the order "guard first, vault second".
        with tempfile.TemporaryDirectory() as vault, tempfile.TemporaryDirectory() as out:
            r = run({"VAULT_PRIVATE_USER": "-"}, vault, out)
            self.assertNotIn("set VAULT_PRIVATE_USER", r.stderr)
            self.assertTrue((Path(out) / "sre").exists())

    def test_refuses_without_the_term_list(self):
        # The owner's private terms are not written in this repository; without the list the import stops rather than
        # publish them by a silent miss.
        with tempfile.TemporaryDirectory() as vault, tempfile.TemporaryDirectory() as out:
            env = {"VAULT_PRIVATE_USER": "-"}
            r = subprocess.run([sys.executable, str(SCRIPT), vault], capture_output=True, text=True,
                               env={k: v for k, v in dict(os.environ, **env, IMPORT_OUT=out).items() if k != "VAULT_PRIVATE_TERMS"})
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("VAULT_PRIVATE_TERMS", r.stderr)
            self.assertFalse((Path(out) / "sre").exists())

    def test_refuses_a_missing_or_empty_term_list(self):
        with tempfile.TemporaryDirectory() as vault, tempfile.TemporaryDirectory() as out:
            empty = Path(out) / "terms.txt"
            empty.write_text("# only a comment\n")
            for path, why in ((str(Path(out) / "missing.txt"), "cannot be read"), (str(empty), "holds no term")):
                r = run({"VAULT_PRIVATE_USER": "-", "VAULT_PRIVATE_TERMS": path}, vault, out)
                self.assertNotEqual(r.returncode, 0)
                self.assertIn(why, r.stderr)

    def test_a_term_of_the_list_is_redacted(self):
        # An invented term stands in for the real ones, which stay in the owner's list.
        sys.path.insert(0, str(SCRIPT.parent))
        import vault_export
        with tempfile.TemporaryDirectory() as d:
            terms = Path(d) / "terms.txt"
            terms.write_text("example = Examplecorp\n")
            self.addCleanup(lambda: vault_export.TERMS.__setitem__(slice(None), []))
            found = vault_export.load_private_terms("test", env={"VAULT_PRIVATE_TERMS": str(terms)})
            text = "Numbers from Examplecorp, and from EXAMPLECORP again."
            for _, rx in found:
                text = rx.sub("[private term]", text)
            self.assertEqual(text, "Numbers from [private term], and from [private term] again.")
            self.assertEqual(vault_export.private_hits("the examplecorp report"), ["private term example"])

    def test_the_import_redacts_a_term_split_across_a_line_or_by_a_soft_hyphen(self):
        # End to end through the script: a two-word invented term broken over a line, and once with a soft hyphen inside.
        # The fixture vault has no standards clusters, so the run stops after writing the SRE space; that part is enough.
        with tempfile.TemporaryDirectory() as vault, tempfile.TemporaryDirectory() as out, tempfile.TemporaryDirectory() as d:
            sre = Path(vault) / "SRE"
            sre.mkdir()
            (sre / "Home.md").write_text("# Home\n\nThe handbook.\n")
            (sre / "x.md").write_text("# A note\n\nNumbers from Example\nHoldings, and from Exam\u00adple Holdings again.\n")
            terms = Path(d) / "terms.txt"
            terms.write_text("example = Example Holdings\n")
            run({"VAULT_PRIVATE_USER": "-", "VAULT_PRIVATE_TERMS": str(terms)}, vault, out)
            text = (Path(out) / "sre" / "x.md").read_text()
            self.assertIn("Numbers from [private term], and from [private term] again.", text)  # in the body and the summary
            self.assertNotIn("example", text.lower())

    def test_a_term_in_a_file_or_folder_name_stops_the_import(self):
        # A name becomes a public file name, URL and origin line and cannot be redacted, so the import stops and names
        # only the label. Once in a note's file name, once in a folder name spelled as a slug.
        for rel in ("Example Holdings notes.md", "example-holdings/x.md"):
            with self.subTest(rel=rel), tempfile.TemporaryDirectory() as vault, tempfile.TemporaryDirectory() as out, \
                    tempfile.TemporaryDirectory() as d:
                sre = Path(vault) / "SRE"
                (sre / rel).parent.mkdir(parents=True, exist_ok=True)
                (sre / "Home.md").write_text("# Home\n\nThe handbook.\n")
                (sre / rel).write_text("# A note\n\nNothing private in here.\n")
                terms = Path(d) / "terms.txt"
                terms.write_text("example = Example Holdings\n")
                r = run({"VAULT_PRIVATE_USER": "-", "VAULT_PRIVATE_TERMS": str(terms)}, vault, out)
                self.assertNotEqual(r.returncode, 0)
                self.assertIn("private term example", r.stderr)
                self.assertNotIn("holdings", r.stderr.lower())
                written = [f.read_text().lower() for f in Path(out).rglob("*.md")]
                self.assertFalse(any("holdings" in t for t in written))

    def test_a_home_path_is_redacted_in_both_spellings(self):
        # An agent's project folder spells the home path with hyphens (found on two published pages, 2026-12-16).
        tree = ast.parse(SCRIPT.read_text(encoding="utf-8"))
        node = next(n.value for n in tree.body if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "REDACT")
        rules = eval(compile(ast.Expression(node), str(SCRIPT), "eval"), {"re": re})  # the list literal of the script itself
        for text, want in (("see /Users/somebody/notes/x.md", "see ~/notes/x.md"),
                           ("(`~/.claude/projects/-Users-somebody/memory/x.md`, memory)", "(`[private path]`, memory)"),
                           ("/Users/somebody/.claude/projects/-Users-somebody/x.md", "[private path]")):
            for _, rx, to in rules:
                text = rx.sub(to, text)
            self.assertEqual(text, want)


if __name__ == "__main__":
    unittest.main()
