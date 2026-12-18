import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from repomem.formatter import format_trace
from repomem import trace


class TraceEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.offline = patch.object(trace, "cbm_cli", return_value={"available": False})
        self.offline.start()
        self.addCleanup(self.offline.stop)
        self.addCleanup(self.temp.cleanup)

    def add(self, path, data):
        p = self.repo / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(data, encoding="utf-8")
        return p

    def test_service_definition_beats_first_matching_stem_and_schema_alias(self):
        self.add("a_schema/snapshot.ts", 'export * as Snapshot from "./schema";\n'
                 'export const Snapshot = Schema.Array(...foo);\n')
        self.add("b_widgets/report.ts", "export interface Snapshot { a: number }\n")
        service = 'export class Service extends Context.Service<Service, Interface>()("@demo/Snapshot") {}'
        self.add("z_runtime/snapshot.ts", "\n\n" + service + "\n")
        d = trace.run_trace(self.repo, "Snapshot")
        self.assertEqual(d["evidence_status"], "declaration")
        self.assertEqual(d["primary_file"], "z_runtime/snapshot.ts")
        self.assertEqual(d["source_evidence"][0], {
            "kind": "service_declaration", "file": "z_runtime/snapshot.ts",
            "line_start": 3, "line_end": 3, "text": service,
        })
        self.assertIn("z_runtime/snapshot.ts:3", format_trace(d))

    def test_method_anchors_real_declaration_before_import_and_call(self):
        self.add("a_app/screen.ts", 'import { createHistoryPrepend } from "../z_ui/history";\n'
                 'const add = createHistoryPrepend(list);\n')
        self.add("z_ui/history.ts", "// function createHistoryPrepend(fakeRef) {}\n"
                 "export function createHistoryPrepend(input: Options) {\n  return input;\n}\n")
        d = trace.run_trace(self.repo, "createHistoryPrepend")
        self.assertEqual(d["primary_file"], "z_ui/history.ts")
        self.assertEqual([(x["kind"], x["line_start"]) for x in d["source_evidence"]],
                         [("declaration", 2), ("call_site", 2), ("import_or_export", 1)])

    def test_equal_definitions_are_ambiguous_unless_query_qualified(self):
        self.add("a/model.ts", "export class Model {}\n")
        self.add("b/model.ts", "export class Model {}\n")
        result = trace.run_trace(self.repo, "Model")
        self.assertEqual(result["evidence_status"], "ambiguous")
        self.assertIsNone(result["primary_file"])
        self.assertEqual({item["file"] for item in result["source_evidence"]}, {"a/model.ts", "b/model.ts"})
        self.assertEqual(trace.run_trace(self.repo, "b.Model")["primary_file"], "b/model.ts")

    def test_english_hints_and_honest_cjk_no_match_with_narrowing(self):
        self.add("long/ui/history.ts", "// preserve scroll position when history loads\n"
                 "export const scrollPosition = previous + current;\n")
        self.add("a_other/value.ts", "const scroll = 1;\n")
        d = trace.run_trace(self.repo, "why does loading older history preserve scroll position")
        self.assertEqual(d["evidence_status"], "lexical")
        self.assertEqual(d["source_evidence"][0]["file"], "long/ui/history.ts")
        self.assertIsNone(d["primary_file"])
        localized = trace.run_trace(self.repo, "向上翻历史消息，为什么视图不跳")
        self.assertEqual(localized["evidence_status"], "no_match")
        self.assertTrue(localized["next_steps"])
        self.assertFalse(localized["source_evidence"])
        self.assertFalse(localized["scan"]["truncated"])

    def test_repo_git_ignores_untracked_and_never_reads_symlinks(self):
        target = self.root / "outside.ts"
        target.write_text("export class Secret {}\n", encoding="utf-8")
        (self.repo / "dir").symlink_to(self.root, target_is_directory=True)
        (self.repo / "link.ts").symlink_to(target)
        self.add("untracked.ts", "export class Secret {}\n")
        self.add("ok.ts", "export class PublicThing {}\n")
        for args in (["init", "-q"], ["add", "ok.ts", "link.ts", "dir"]):
            subprocess.run(["git", *args], cwd=self.repo, check=True, capture_output=True)
        result = trace.run_trace(self.repo, "Secret")
        self.assertEqual(result["evidence_status"], "no_match")
        self.assertNotIn("outside.ts", json.dumps(result))
        self.assertNotIn("untracked.ts", json.dumps(result))
        self.assertNotIn("link.ts", json.dumps(result))

    def test_size_and_entry_budget_are_reported_and_contain_excerpts(self):
        self.add("a.ts", "x" * 1024)
        self.add("b.ts", "export class X {} // " + "汉" * 200)
        with patch.object(trace, "MAX_FILE_BYTES", 768):
            d = trace.run_trace(self.repo, "X")
        self.assertTrue(d["scan"]["truncated"])
        self.assertLessEqual(d["scan"]["bytes_read"], 768)
        self.assertLessEqual(len(d["source_evidence"][0]["text"].encode()), trace.MAX_EXCERPT_BYTES)
        with patch.object(trace, "MAX_SCAN_BYTES", 100):
            budget = trace.run_trace(self.repo, "X")
        self.assertEqual(budget["evidence_status"], "no_match")
        self.assertTrue(budget["scan"]["truncated"])
        self.assertLessEqual(budget["scan"]["bytes_read"], 100)

    def test_only_exact_identifiers_can_reach_optional_cbm(self):
        with patch.object(trace, "cbm_cli", return_value={"available": True, "ok": True, "data": ["graph row"]}) as cbm:
            d = trace.run_trace(self.repo, "Snapshot') abused")
            self.assertNotEqual(d["evidence_status"], "declaration")
            trace.run_trace(self.repo, "Snapshot\nfalse")
            cbm.assert_not_called()
            ok = trace.run_trace(self.repo, "pkg.Snapshot")
        self.assertEqual(cbm.call_count, 2)
        self.assertEqual(ok["cbm_trace"]["filtered_calls"], ["graph row"])
        self.assertIn("'pkg.Snapshot'", cbm.call_args_list[0][0][1]["query"])

    def test_ambiguous_or_untrusted_query_echo_drops_control_codes(self):
        d = trace.run_trace(self.repo, "bad\x1b[32m")
        self.assertNotIn("\x1b", format_trace(d))
        self.assertEqual(d["evidence_status"], "invalid_query")
        self.assertLessEqual(len(trace.run_trace(self.repo, "a" * 100_000)["symbol"]), 256)


if __name__ == "__main__":
    unittest.main()
