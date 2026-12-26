"""Tests for the SIM schema: fail closed, merge identical names, preserve history."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

CONTEXT_DIR = Path(__file__).resolve().parents[1]
if str(CONTEXT_DIR) not in sys.path:
    sys.path.insert(0, str(CONTEXT_DIR))

import sim  # noqa: E402


def _attempt(**overrides):
    base = {
        "round": 1,
        "accepted": True,
        "what": "Raise retrieval snippet window from 3 to 5 lines",
        "rationale": "Short windows hid the owning test next to the failing symbol",
        "files": ["src/context/scaffold.py"],
        "predicted": ["scaffold-owning-test"],
        "fixed": [],
        "missed": ["scaffold-owning-test"],
        "passed": 3,
        "total": 4,
        "domain": "context-compiler",
        "benchmark": "bench-context.py",
        "policy": "deterministic-v2",
        "harness_generation": 0,
        "recorded_at": "2026-12-26T21:00:00Z",
    }
    base.update(overrides)
    return base


class TestSimSchema(unittest.TestCase):
    def test_empty_sim_validates(self) -> None:
        self.assertEqual(sim.validate_sim(sim.empty_sim()), [])

    def test_rejects_missing_rationale(self) -> None:
        bad = _attempt(rationale="")
        errors = sim.validate_attempt(bad)
        self.assertTrue(any("rationale" in e for e in errors))

    def test_rejects_non_list_predicted(self) -> None:
        bad = _attempt(predicted="scaffold-owning-test")
        errors = sim.validate_attempt(bad)
        self.assertTrue(any("predicted must be a list" in e for e in errors))

    def test_rejects_acceptance_marker(self) -> None:
        bad = _attempt(rationale="Tune until win_rate clears the gate")
        errors = sim.validate_attempt(bad)
        self.assertTrue(any("win_rate" in e for e in errors))

    def test_round_zero_is_valid(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            result = sim.append_attempt(
                root,
                name="baseline freeze has no outcome history",
                attempt=_attempt(round=0, recorded_at="2026-12-26T21:00:00Z"),
            )
            self.assertTrue(result["ok"], result)
            data, errors = sim.load_sim(root)
            self.assertEqual(errors, [])
            assert data is not None
            self.assertEqual(data["problems"][0]["opened_round"], 0)

    def test_append_creates_then_merges_identical_name(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            first = sim.append_attempt(root, name="prime omits owning tests", attempt=_attempt())
            self.assertTrue(first["ok"], first)
            self.assertFalse(first["merged"])
            second = sim.append_attempt(
                root,
                name="prime omits owning tests",
                attempt=_attempt(
                    round=2,
                    accepted=False,
                    predicted=["scaffold-owning-test"],
                    fixed=["scaffold-owning-test"],
                    missed=[],
                    passed=4,
                    recorded_at="2026-12-26T22:00:00Z",
                ),
            )
            self.assertTrue(second["ok"], second)
            self.assertTrue(second["merged"])
            data, errors = sim.load_sim(root)
            self.assertEqual(errors, [])
            assert data is not None
            self.assertEqual(len(data["problems"]), 1)
            attempts = data["problems"][0]["attempts"]
            self.assertEqual(len(attempts), 2)
            self.assertEqual(attempts[0]["missed"], ["scaffold-owning-test"])
            self.assertEqual(attempts[1]["fixed"], ["scaffold-owning-test"])
            md = sim.sim_md_path(root).read_text(encoding="utf-8")
            self.assertIn("prime omits owning tests", md)
            self.assertIn("Short windows hid the owning test", md)
            self.assertIn("benchmark=bench-context.py", md)

    def test_validate_fails_closed_on_missing_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data, errors = sim.load_sim(Path(tmp), missing_ok=False)
            self.assertIsNone(data)
            self.assertTrue(errors)

    def test_seed_writes_empty_valid_record(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            result = sim.seed_sim(root)
            self.assertTrue(result["ok"], result)
            data, errors = sim.load_sim(root)
            self.assertEqual(errors, [])
            assert data is not None
            self.assertEqual(data["problems"], [])
            raw = json.loads(sim.sim_path(root).read_text(encoding="utf-8"))
            self.assertEqual(raw["format"], sim.SIM_FORMAT)


if __name__ == "__main__":
    unittest.main()
