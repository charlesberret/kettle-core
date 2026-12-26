"""Blind captured brief refreshes and record independent scores for the judge."""

from __future__ import annotations

import argparse
import json
import secrets
from pathlib import Path

from .brief_refresh import FIXTURE, digest, fixture_manifest, write_json
from .engine import run_id_for, write_scores
from .rubric import load_rubric
from .scenarios import JUDGE_ROOT

RUBRIC = JUDGE_ROOT / "rubrics/brief-refresh.md"


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def blind(runs: list[Path], out: Path) -> None:
    runs = [run.resolve() for run in runs]
    if len(set(runs)) != len(runs):
        raise ValueError("each captured run must be supplied once")
    secrets.SystemRandom().shuffle(runs)
    packet = {}
    key = {}
    fixture = fixture_manifest(FIXTURE)
    for index, run in enumerate(runs, 1):
        if read_json(run / "result.json")["fixture_manifest"] != fixture:
            raise ValueError(f"{run.name}: captured fixture differs from the current source files")
        label = f"sample-{index:02d}"
        queue = read_json(run / "queue-after.json")
        root = read_json(run / "registry.json")["projects"][0]["root"]
        packet[label] = []
        for row in queue["entries"]:
            source = Path(row["path"]).relative_to(root).as_posix()
            packet[label].append({
                "id": row["id"], "source": source, "status": row["status"],
                "brief": row["brief"].replace(root + "/", "").replace(root, "(desk)"),
                "ask": row["ask"].replace(root + "/", "").replace(root, "(desk)"),
            })
        key[label] = str(run)

    sources = {name.removeprefix("project/"): (FIXTURE / name).read_text(encoding="utf-8")
               for name in fixture if name.startswith("project/")}
    # Reproduce the actual path names used when this fixture is staged.
    sources = {".kettle/" + name.removeprefix("desk/") if name.startswith("desk/") else name: body
               for name, body in sources.items()}
    out.mkdir(parents=True, mode=0o700, exist_ok=False)
    write_json(out / "packet.json", {
        "rubric": RUBRIC.read_text(encoding="utf-8"),
        "answer_key": (FIXTURE / "answer-key.md").read_text(encoding="utf-8"),
        "sources": sources,
        "samples": packet,
    })
    write_json(out / "key.json", key)


def score(packet_path: Path, ratings_path: Path, out: Path) -> None:
    packet = read_json(packet_path)
    if packet["rubric"] != RUBRIC.read_text(encoding="utf-8"):
        raise ValueError("the rubric changed after the reviewer packet was prepared")
    samples = packet["samples"]
    raw_ratings = ratings_path.read_bytes()
    ratings = json.loads(raw_ratings)["ratings"]
    by_id = {rating["id"]: rating for rating in ratings}
    if len(ratings) != len(by_id) or by_id.keys() != samples.keys():
        raise ValueError("ratings must cover each blinded sample exactly once")
    rubric = load_rubric(RUBRIC)
    runner = "recorded-ratings sha256=" + digest(raw_ratings)
    rows = []
    for label, entries in samples.items():
        rating = by_id[label]
        observations = rating["observations"]
        if not entries or set(observations) != {entry["id"] for entry in entries}:
            raise ValueError(f"{label}: observations must cover each entry")
        points = 0
        critical_failure = 0
        for entry_id, observation in observations.items():
            twice, critical, evidence = (observation[key] for key in ("twice", "critical", "evidence"))
            if type(twice) is not int or not 0 <= twice <= 10:
                raise ValueError(f"{label}/{entry_id}: twice must be an integer from 0 to 10")
            if type(critical) is not int or critical not in (0, 1):
                raise ValueError(f"{label}/{entry_id}: critical must be 0 or 1")
            if not isinstance(evidence, str) or not evidence.strip():
                raise ValueError(f"{label}/{entry_id}: evidence is required")
            points += twice
            critical_failure = max(critical_failure, critical)
        count = len(entries)
        briefs = (2 * points + count) // (2 * count)
        notes = rating["notes"]
        if not isinstance(notes, str) or not notes.strip():
            raise ValueError(f"{label}: a scoring rationale is required")
        rows.append({
            "scenario": label,
            "run_id": run_id_for(rubric.sha256, label, runner),
            "runner": runner,
            "rubric_version": rubric.version,
            "rubric_sha256": rubric.sha256,
            "scores": {"briefs_twice": briefs, "critical_failure": critical_failure},
            "notes": notes,
        })
    write_scores(out, rows)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    prepare = sub.add_parser("blind", help="prepare a packet and a separate private key")
    prepare.add_argument("runs", type=Path, nargs="+")
    prepare.add_argument("--out", type=Path, required=True)
    record = sub.add_parser("score", help="validate independent ratings and write judge scores")
    record.add_argument("--packet", type=Path, required=True)
    record.add_argument("--ratings", type=Path, required=True)
    record.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "blind":
            blind(args.runs, args.out)
        else:
            score(args.packet, args.ratings, args.out)
    except (OSError, KeyError, TypeError, ValueError) as exc:
        parser.exit(1, f"brief review: {exc}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
