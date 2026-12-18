from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from repomem.formatter import format_scout
from repomem.scout import build_work_units, run_scout


class ScoutWorkUnitsTest(unittest.TestCase):
    def write(self, repo: Path, rel: str, size: int = 1) -> None:
        path = repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x" * size)

    def test_explicit_path_batches_are_disjoint_bounded_and_physical(self) -> None:
        with TemporaryDirectory() as folder:
            repo = Path(folder)
            entries = [
                ("alpha/service/package.json", 1),
                ("beta/service/go.mod", 1),
                ("alpha/service/src/apple.py", 6),
                ("alpha/service/src/berry.py", 6),
                ("alpha/service/src/cherry.py", 4),
                ("beta/service/a.go", 2),
                ("beta/service/b.go", 2),
                ("beta/service/c.go", 2),
                ("docs/example.py", 1),
                ("README.md", 1),
            ]
            for rel, size in entries:
                self.write(repo, rel, size)
            files = [rel for rel, _ in entries]
            result = build_work_units(repo, files, max_source_bytes=10, max_files=2)
            self.assertEqual(result, build_work_units(repo, list(reversed(files))+files,
                                                      max_source_bytes=10, max_files=2))
            self.assertEqual([(u["scope"], u["batch"], u["source_bytes"])
                              for u in result["units"]],
                             [("alpha/service", 1, 6), ("alpha/service", 2, 10),
                              ("beta/service", 1, 4), ("beta/service", 2, 2)])
            paths = [p for u in result["units"] for p in u["paths"]]
            self.assertEqual(len(paths), len(set(paths)))
            self.assertEqual(result["coverage"]["batched_paths"], 6)
            self.assertTrue(all(len(u["paths"]) <= 2 for u in result["units"]))

    def test_indivisible_unavailable_and_symlink_paths_are_reported_separately(self) -> None:
        with TemporaryDirectory() as folder:
            repo = Path(folder)
            self.write(repo, "src/engine/oversized.py", 11)
            self.write(repo, "src/engine/normal.py", 10)
            link = repo / "src/engine/shortcut.py"
            link.symlink_to(link.with_name("normal.py"))
            result = build_work_units(repo, [
                "src/engine/oversized.py", "src/engine/normal.py",
                "src/engine/shortcut.py", "src/engine/gone.py",
            ], max_source_bytes=10)
            self.assertEqual(result["units"][0]["paths"], ["src/engine/normal.py"])
            self.assertEqual(result["oversized"], [
                {"path": "src/engine/oversized.py", "scope": "src/engine", "source_bytes": 11},
            ])
            self.assertEqual({f["reason"] for f in result["omitted"]},
                             {"unavailable", "symlink_or_noncanonical_path"})
            self.assertEqual(result["coverage"], {
                "classified_production_paths": 4, "batched_paths": 1,
                "oversized_indivisible_paths": 1, "other_omitted_paths": 2,
                "batched_pct": 25.0,
            })

    def test_scout_preserves_legacy_domain_data_and_links_to_full_batch_paths(self) -> None:
        with TemporaryDirectory() as folder:
            repo = Path(folder)
            self.write(repo, "src/storage/store.py")
            scout = run_scout(repo)
            self.assertIn("suggested_domain_groups", scout["domains"])
            self.assertEqual(scout["work_units"]["units"][0]["paths"], ["src/storage/store.py"])
            compact = format_scout(scout)
            self.assertIn("Scout work units (1 physical path batches", compact)
            self.assertIn("scout --format json", compact)
            self.assertIn("src/storage/store.py", compact)

    def test_compact_cap_uses_encoded_bytes_and_signals_omissions(self) -> None:
        with TemporaryDirectory() as folder:
            scout = run_scout(Path(folder))
            scout["entrypoint_samples"] = ["é" * 1050] * 20
            compact = format_scout(scout)
            self.assertLess(len((compact + "\n").encode("utf-8")), 25 * 1024)
            self.assertIn("Compact output capped", compact)
            self.assertIn("Scout work units", compact)
