"""Build datasets/processed/nilm_master.h5 from the raw PLAID files."""

from __future__ import annotations

import argparse
import collections
import hashlib
import json
import os
import platform
import shutil
import sys
import time
from datetime import datetime, timezone
from multiprocessing import Pool
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import h5py  # noqa: E402
import numpy as np  # noqa: E402

from nilm_data import plaid_extractor as plaid  # noqa: E402
from nilm_data.hdf5_writer import COMPRESSION, COMPRESSION_LEVEL, MasterWriter  # noqa: E402
from nilm_data.schema import SCHEMA_VERSION, Recording  # noqa: E402
from nilm_data.validation import check_master_basic  # noqa: E402

DEFAULT_RAW = ROOT / "datasets" / "raw" / "plaid"
DEFAULT_OFFICIAL = ROOT / "datasets" / "reference" / "plaid_figshare_10084619_v2"
DEFAULT_OUTPUT = ROOT / "datasets" / "processed" / "nilm_master.h5"
CSV_TO_OUTPUT_RATIO = 0.6
SPACE_MARGIN_BYTES = 256 * 1024**2


def file_digest(path: Path, algorithm: str = "sha256") -> str:
    digest = hashlib.new(algorithm)
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 24), b""):
            digest.update(block)
    return digest.hexdigest()


def _read_csv(path: str) -> tuple[str, int, np.ndarray, np.ndarray]:
    content = Path(path).read_bytes()
    voltage, current = plaid.parse_csv_waveforms(content)
    return hashlib.sha256(content).hexdigest(), len(content), voltage, current


def _parallel_read(pool: Pool, paths: list[str], batch: int):
    """Yield parsed CSVs in order, keeping at most two batches in memory."""
    batches = [paths[i : i + batch] for i in range(0, len(paths), batch)]
    pending = pool.map_async(_read_csv, batches[0], chunksize=1) if batches else None
    for index in range(len(batches)):
        results = pending.get()
        if index + 1 < len(batches):
            pending = pool.map_async(_read_csv, batches[index + 1], chunksize=1)
        yield from results


def _relative(path: Path) -> str:
    return path.resolve().relative_to(ROOT).as_posix()


def _official_identical_keys(extractor: plaid.PlaidExtractor) -> dict[str, list[str]]:
    by_content = collections.defaultdict(list)
    for key, body in extractor.official[plaid.AGGREGATED].items():
        by_content[json.dumps(body, sort_keys=True)].append(key)
    result = {}
    for source, raw in extractor.raw_metadata.items():
        if source.subset != plaid.AGGREGATED:
            continue
        body = plaid.metadata_body(source.subset, json.loads(raw))
        if extractor.official_flags(source, body):
            result[str(source.record_id)] = by_content.get(json.dumps(body, sort_keys=True), [])
    return result


def dataset_info(extractor: plaid.PlaidExtractor, metadata: list[dict]) -> dict:
    by_subset = collections.Counter(m["source_subset"] for m in metadata)
    flags = collections.Counter((m["source_subset"], f) for m in metadata for f in m["quality_flags"])
    labels = collections.Counter((m["source_subset"], l) for m in metadata for l in m["labels"])
    numbering = {}
    for subset in plaid.SUBSETS:
        numbers = [m["_number"] for m in metadata if m["source_subset"] == subset]
        ids = [m["source_record_id"] for m in metadata if m["source_subset"] == subset]
        numbering[subset] = {
            "source_ids": f"{min(ids)}..{max(ids)}",
            "recordings": f"recording_{min(numbers):04d}..recording_{max(numbers):04d}",
            "order": "ascending numeric source ID",
        }
    return {
        "schema_version": SCHEMA_VERSION,
        "sources": [plaid.source_info()],
        "record_counts": {"total": len(metadata), **{s: by_subset[s] for s in plaid.SUBSETS}},
        "numbering": {plaid.SOURCE_DATASET: numbering},
        "quality_flag_counts": {f"{s}/{f}": n for (s, f), n in sorted(flags.items())},
        "label_counts": {f"{s}/{l}": n for (s, l), n in sorted(labels.items())},
        "known_issues": plaid.known_issues(),
        "official_online_conflicts": {
            "aggregated_local_id_to_identical_official_keys": _official_identical_keys(extractor),
        },
        "waveforms": {
            "units": {"voltage": "V", "current": "A"},
            "dtype": "float64",
            "storage": f"{COMPRESSION} level {COMPRESSION_LEVEL} with shuffle, chunked; lossless",
            "processing": "none (no resampling, filtering, normalisation or alignment)",
        },
    }


def estimate_output_bytes(raw_dir: Path, output: Path) -> int:
    """Existing output size, else a conservative fraction of the CSV size, plus a safety margin."""
    if output.exists():
        return output.stat().st_size + SPACE_MARGIN_BYTES
    csv_bytes = sum(p.stat().st_size for d in plaid.CSV_DIRS.values() for p in (raw_dir / d).iterdir())
    return int(csv_bytes * CSV_TO_OUTPUT_RATIO) + SPACE_MARGIN_BYTES


def preflight(output: Path, overwrite: bool, required_bytes: int) -> None:
    if output.exists() and not overwrite:
        raise FileExistsError(f"{output} already exists; pass --overwrite to replace it")
    free = shutil.disk_usage(output.parent).free
    if free < required_bytes:
        raise OSError(
            f"Insufficient disk space in {output.parent}: {free} bytes free, about {required_bytes} bytes needed"
        )


def write_atomically(output: Path, write: Callable[[Path], None], expected_count: int) -> None:
    """Write to a temporary file beside output, check it, then os.replace; remove only the temp file on failure."""
    temp = output.with_name(f"{output.name}.partial-{os.getpid()}")
    try:
        write(temp)
        check_master_basic(temp, expected_count)
        os.replace(temp, output)
    except BaseException:
        temp.unlink(missing_ok=True)
        raise


def _write_plaid(path: Path, extractor: plaid.PlaidExtractor, source_files: list, workers: int, started: float) -> None:
    paths = [str(extractor.csv_path(s)) for s in extractor.sources]
    metadata_list = []
    with MasterWriter(path) as writer, Pool(workers) as pool:
        for source, (sha, size, voltage, current) in zip(extractor.sources, _parallel_read(pool, paths, workers * 4)):
            metadata, appliances = extractor.build_metadata(source, voltage.shape[0])
            writer.add(Recording(source.number, voltage, current, metadata, appliances))
            metadata_list.append({**metadata, "_number": source.number})
            source_files.append({"path": _relative(extractor.csv_path(source)), "size": size, "sha256": sha})
            if writer.count % 100 == 0:
                print(f"{writer.count}/{len(paths)} recordings written", flush=True)
        creation_info = {
            "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "builder": _relative(Path(__file__)),
            "python": platform.python_version(),
            "platform": platform.platform(),
            "numpy": np.__version__,
            "h5py": h5py.__version__,
            "hdf5": h5py.version.hdf5_version,
            "build_seconds": round(time.time() - started, 1),
            "source_files": source_files,
        }
        writer.finalize(dataset_info(extractor, metadata_list), creation_info)


def build(raw_dir: Path, official_dir: Path, output: Path, workers: int, overwrite: bool = False) -> None:
    preflight(output, overwrite, estimate_output_bytes(raw_dir, output))
    started = time.time()
    for subset, name in plaid.OFFICIAL_METADATA_FILES.items():
        if file_digest(official_dir / name, "md5") != plaid.OFFICIAL_METADATA_MD5[subset]:
            raise ValueError(f"Checksum mismatch for {official_dir / name}")
    extractor = plaid.PlaidExtractor(raw_dir, official_dir)
    source_h5 = raw_dir / plaid.SOURCE_HDF5_NAME
    source_files = [
        {"path": _relative(source_h5), "size": source_h5.stat().st_size, "sha256": file_digest(source_h5)}
    ] + [
        {"path": _relative(official_dir / n), "size": (official_dir / n).stat().st_size,
         "sha256": file_digest(official_dir / n)}
        for n in plaid.OFFICIAL_METADATA_FILES.values()
    ]
    write_atomically(
        output,
        lambda path: _write_plaid(path, extractor, source_files, workers, started),
        len(extractor.sources),
    )
    print(f"Wrote {len(extractor.sources)} recordings to {output} in {time.time() - started:.0f} s")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-dir", type=Path, default=DEFAULT_RAW)
    parser.add_argument("--official-dir", type=Path, default=DEFAULT_OFFICIAL)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--overwrite", action="store_true", help="replace an existing output file once the new one is built and checked")
    args = parser.parse_args()
    build(args.raw_dir, args.official_dir, args.output, args.workers, args.overwrite)


if __name__ == "__main__":
    main()
