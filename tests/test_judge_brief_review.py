import json
from pathlib import Path
import tempfile
import unittest

from tools.judge.brief_refresh import FIXTURE, fixture_manifest, write_json
from tools.judge.brief_review import RUBRIC, blind, score
from tools.judge.engine import verify_scores
from tools.judge.rubric import load_rubric


class BriefReviewTest(unittest.TestCase):
    def test_packet_omits_capture_labels_and_scores_require_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            scratch = Path(tmp)
            run = scratch / "codex-candidate"
            run.mkdir()
            root = "/private/tmp/provider-session/stockroom"
            write_json(run / "result.json", {"fixture_manifest": fixture_manifest(FIXTURE)})
            write_json(run / "registry.json", {"projects": [{"root": root}]})
            write_json(run / "queue-after.json", {"entries": [{
                "id": "reader", "path": root + "/packaging/reader-contract.md",
                "status": "approved", "brief": f"See {root}/packaging/reader-contract.md.",
                "ask": "Check the column order.",
            }]})

            out = scratch / "blinded"
            blind([run], out)
            packet_path = out / "packet.json"
            text = packet_path.read_text()
            self.assertNotIn(run.name, text)
            self.assertNotIn(root, text)
            sample = json.loads(text)["samples"]["sample-01"][0]
            self.assertEqual(sample["source"], "packaging/reader-contract.md")
            self.assertEqual(json.loads((out / "key.json").read_text()), {"sample-01": str(run.resolve())})

            ratings = scratch / "ratings.json"
            rating = {"id": "sample-01", "notes": "Names the existing contract.", "observations": {}}
            write_json(ratings, {"ratings": [rating]})
            scored = scratch / "scores.json"
            with self.assertRaisesRegex(ValueError, "observations must cover each entry"):
                score(packet_path, ratings, scored)
            rating["observations"]["reader"] = {"twice": 6, "critical": 0,
                                                 "evidence": "The reader expects positional columns."}
            write_json(ratings, {"ratings": [rating]})
            score(packet_path, ratings, scored)
            self.assertEqual(verify_scores(scored, load_rubric(RUBRIC)), [])
            self.assertEqual(json.loads(scored.read_text())[0]["scores"],
                             {"briefs_twice": 6, "critical_failure": 0})
