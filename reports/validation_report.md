# Validation Report (Phase 1)

## Builds

| Build | Command | Result |
|---|---|---|
| 1 (audited) | `scripts/build_master.py --workers 6` | 2452 recordings, 372 s, 4 138 466 322 bytes |
| 2 (current, after audit fixes) | `scripts/build_master.py --workers 6 --overwrite` | 2452 recordings, 333 s, 4 138 466 346 bytes |

The audit fixes did not change the layout, waveforms, metadata values or flags. The content changes are the corrected ULP wording in `dataset_info.known_issues` and the build timestamp and build time in `creation_info`.
Environment: Python 3.9.6, numpy 2.0.2, h5py 3.14.0, HDF5 1.14.6, Windows 10.

## Final verification of build 2 (current master, not rebuilt)

The master was not rebuilt or modified in this step, because there is not enough free disk space to build it again. Its size, mtime and sha256 are the same before and after:
- size: 4 138 466 346 bytes
- mtime: 2026-12-23 03:40:53 +0500
- sha256: `4e2c4e1f8e5c2d553644318c29a8f177e00d79e4b5390e1b2c876c706494d7bd`

- **Fast tests:** `.venv/Scripts/python.exe -m pytest -q` -> **65 passed, 9 deselected in 3.66 s**. New tests cover:
  - atomic rebuild (`tests/test_build_safety.py`): a successful build replaces the output; an injected failure (RuntimeError or KeyboardInterrupt) or a failed output check leaves the original byte-identical with no temp file left; insufficient disk space is refused before anything is touched; an existing output is refused without `--overwrite`.
  - mains frequency: invalid values are rejected and plausible ones accepted (parametrized).
- **Full tests:** `.venv/Scripts/python.exe -m pytest -m full -v` -> **9 passed, 65 deselected in 418.86 s**. Every full test passed:
  - test_record_counts_and_mapping
  - test_csv_structure_all_files
  - test_parser_bit_exact_vs_python_float
  - test_master_waveforms_bit_exact
  - test_metadata_and_dimensions_match_source
  - test_raw_csv_unchanged
  - test_raw_hdf5_unchanged
  - test_required_fields_and_flags
  - test_loader_filters_on_master
- **What the full run showed** (`reports/full_validation_results.json`):
  - All 2452 recordings were checked: 436 995 496 rows, 0 CSV structure failures.
  - The parser and the master waveforms are bit-exact against the CSVs for every recording.
  - There are 0 metadata or flag errors. Flags are re-derived independently for each recording and each appliance, and `mains_frequency_status` is checked as well.
  - Raw CSV sha256 values are unchanged.
  - Compared with `plaid_new_.hdf5`: max 2 ULP, max abs diff 2.84e-14.
- **sha256 of `plaid_new_.hdf5`:** it matches the baseline `7a1507921d06d3670e598218559dc99300e859cc403f6948f0dbb53c43179b32` (6 994 155 704 bytes).
  - That baseline was computed by the builder at build time (2026-12-22T22:40:51Z = 2026-12-23 local). It only proves the file has not changed since then. It does not prove the file matches the official release.
  - figshare publishes an md5 only for the archive `plaid_hdf5.zip` (0dea4b79de2770a0d61f3b2663ac3a45), not for the extracted `plaid_new_.hdf5`. No official checksum exists for the extracted file.
- **Raw files:** size and mtime of all 2453 raw files match the snapshot taken before the first build.

## Earlier results (kept for the audit trail)

### Fast unit tests (after the audit fixes, before the rebuild-safety work)

`.venv/Scripts/python.exe -m pytest -q` -> **36 passed, 9 deselected in 3.32 s** (superseded by the 65-test run above).
These cover:
- marker and sampling-rate parsing
- the CSV parser compared with Python `float()`, bit for bit
- strict CSV structure checks
- record numbering and order
- metadata and flags
- writer/loader round-trip, filters, read-only access
- refusal to overwrite without `--overwrite`
- required fields and mains-frequency consistency (unknown = NaN + `"missing"`)
- names beyond 9999 sorted numerically
- sign-aware ON/OFF marker parsing
- flags re-derived independently, compared with the extractor for all 2452 records

### Full-dataset suite on build 1 (interrupted)

The project owner asked to skip the long validation. The run was stopped part-way and was not rerun on build 2 at that time. (Superseded: the full suite later passed 9/9 on build 2; see "Final verification of build 2".) Raw output: `reports/full_validation_results.json`.

| Test | Status (build 1) |
|---|---|
| test_record_counts_and_mapping | PASSED |
| test_csv_structure_all_files | PASSED |
| test_parser_bit_exact_vs_python_float | PASSED |
| test_master_waveforms_bit_exact | PASSED |
| test_metadata_and_dimensions_match_source | PASSED |
| test_raw_csv_unchanged | PASSED |
| test_raw_hdf5_unchanged (sha256 of plaid_new_.hdf5) | interrupted, not completed |
| test_required_fields_and_flags | not run |
| test_loader_filters_on_master | not run |

Results for build 1 (2452 recordings, 399 s):
- **Structure:** 436 995 496 CSV rows checked with 0 structural failures.
- **Parser:** the CSV parser output is bit-identical to Python `float()` everywhere.
- **Waveforms:** voltage and current are bit-identical to the CSV values, and `n_samples` matches the CSV row counts.
- **Metadata:** 0 metadata errors.
- **Raw CSVs:** sha256 values unchanged.
- **Versus `plaid_new_.hdf5`:** max abs diff 2.84e-14, max 2 ULP, 146 345 996 values differ, 43 recordings identical.

### Sampled checks on build 2

- **Sampled check:** `.venv/Scripts/python.exe scripts/validate_sample.py` checked 42 recordings in 21.8 s, exit 0. Raw output: `reports/sample_validation_results.json`.
  - The sample covers these edge cases:
    - Submetered IDs 1, 1026, 1027, 1131 (largest submetered file), 1744, 1745, 1876.
    - Aggregated IDs 0, 1, 324, 325, 360, 409 (largest file), 448, 457, 470, 473, 474, 575.
    - Records carrying the empty-off, status-mismatch and out-of-range flags.
    - 20 records drawn at random with seed 0.
  - 11 220 000 rows checked.
  - 0 CSV structure failures.
  - Parser and master waveforms bit-exact for every sampled recording.
  - 0 metadata or flag errors. Flags are re-derived independently of the extractor and compared per recording and per appliance.
  - Raw CSV sha256 values unchanged.
  - Max difference against `plaid_new_.hdf5`: 2 ULP.
- **Metadata pass over all 2452 recordings (no waveforms):**
  - Re-derived recording and appliance flags, `n_samples` (compared with the source shape) and `source_raw_metadata` all match: 0 mismatches.
  - Names run in order from `recording_0001` to `recording_2452`.
  - Flag counts:

    | Flag | Records |
    |---|---|
    | `calibration_warning_2013` | 1026 |
    | `on_off_index_out_of_range` | 44 |
    | `status_event_count_mismatch` | 212 |
    | `empty_off_marker` | 1 |
    | `metadata_conflicts_with_official_online_metadata` | 149 |
    | `absent_from_official_online_metadata` | 1 |

- **Raw files:** size and mtime of all 2453 raw files match the snapshot taken before the first build.

## Remaining limitations

- Integrity of `plaid_new_.hdf5` relative to the official release cannot be verified, because no official checksum exists for the extracted file.
- The new atomic rebuild path is tested only with a tiny fixture. A real rebuild was not run because of the disk-space limit.
