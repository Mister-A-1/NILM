"""Quick validation of a sample of recordings (edge cases plus a seeded random draw)."""

from __future__ import annotations

import argparse
import json
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from nilm_data import plaid_extractor as plaid  # noqa: E402
from nilm_data.loader import NILMDataset  # noqa: E402
from nilm_data.validation import run_full_validation  # noqa: E402

MASTER = ROOT / "datasets" / "processed" / "nilm_master.h5"
RAW = ROOT / "datasets" / "raw" / "plaid"
OFFICIAL = ROOT / "datasets" / "reference" / "plaid_figshare_10084619_v2"


def select(ds: NILMDataset, n_random: int, seed: int) -> list[str]:
    names = ds.recording_names()
    metas = {n: ds.metadata(n) for n in names}
    by_key = {(m["source_subset"], m["source_record_id"]): n for n, m in metas.items()}
    edges = [(plaid.SUBMETERED, i) for i in (1, 1026, 1027, 1131, 1744, 1745, 1876)]
    edges += [(plaid.AGGREGATED, i) for i in (0, 1, 324, 325, 360, 409, 448, 457, 470, 473, 474, 575)]
    chosen = {by_key[k] for k in edges}
    for flag in (plaid.FLAG_EMPTY_OFF, plaid.FLAG_STATUS_MISMATCH, plaid.FLAG_INDEX_OUT_OF_RANGE):
        chosen.add(next(n for n in names if flag in metas[n]["quality_flags"]))
    rest = sorted(set(names) - chosen)
    chosen |= set(random.Random(seed).sample(rest, n_random))
    return sorted(chosen)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--random", type=int, default=20)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--output", type=Path, default=ROOT / "reports" / "sample_validation_results.json")
    args = parser.parse_args()
    started = time.time()
    with NILMDataset(MASTER) as ds:
        names = select(ds, args.random, args.seed)
    results = run_full_validation(MASTER, RAW, OFFICIAL, workers=4, names=names)
    summary = {
        "elapsed_seconds": round(time.time() - started, 1),
        "recordings_checked": len(results),
        "names": names,
        "total_rows": sum(r.get("n_rows", 0) for r in results),
        "csv_structure_failures": [r["name"] for r in results if r["csv_errors"]],
        "parser_not_bit_exact": [r["name"] for r in results if not r.get("parser_bit_exact")],
        "master_not_bit_exact": [r["name"] for r in results if not r.get("master_bit_exact")],
        "raw_sha256_changed": [r["name"] for r in results if not r["raw_sha256_unchanged"]],
        "recordings_with_errors": {r["name"]: r["errors"] for r in results if r["errors"]},
        "source_h5_max_ulp": max(r.get("source_h5_max_ulp", 0) for r in results),
    }
    args.output.write_text(json.dumps(summary, indent=1))
    print(json.dumps(summary, indent=1))
    ok = not any(summary[k] for k in ("csv_structure_failures", "parser_not_bit_exact", "master_not_bit_exact",
                                       "raw_sha256_changed", "recordings_with_errors"))
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
