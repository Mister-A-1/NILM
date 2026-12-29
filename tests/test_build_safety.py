import importlib.util
from collections import namedtuple

import numpy as np
import pytest

from nilm_data.hdf5_writer import MasterWriter
from nilm_data.schema import REQUIRED_FIELDS, Recording

from conftest import ROOT

DiskUsage = namedtuple("DiskUsage", "total used free")


@pytest.fixture(scope="module")
def build_master():
    spec = importlib.util.spec_from_file_location("build_master", ROOT / "scripts" / "build_master.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _fixture_recording(number):
    """Tiny test-only fixture; not PLAID data."""
    values = np.arange(8, dtype=np.float64) + number
    metadata = {name: "" for name in REQUIRED_FIELDS}
    metadata.update(
        source_dataset="FIXTURE", source_record_id=number, sampling_rate_hz=1000.0, mains_frequency_hz=50.0,
        mains_frequency_status="fixture", n_samples=8, n_appliances=1, labels=["x"], missing_fields=[], quality_flags=[],
    )
    return Recording(number, values, -values, metadata)


def _writer(count, fail_after=None, exc=RuntimeError):
    def write(path):
        with MasterWriter(path) as writer:
            for number in range(1, count + 1):
                if fail_after is not None and number > fail_after:
                    raise exc("injected failure")
                writer.add(_fixture_recording(number))
            writer.finalize({}, {})
    return write


@pytest.fixture
def original(tmp_path):
    path = tmp_path / "master.h5"
    _writer(1)(path)
    return path, path.read_bytes()


def _leftovers(path):
    return [p.name for p in path.parent.iterdir() if ".partial" in p.name]


def test_success_replaces_output(build_master, original):
    path, before = original
    build_master.write_atomically(path, _writer(3), expected_count=3)
    assert path.read_bytes() != before
    from nilm_data.loader import NILMDataset

    with NILMDataset(path) as ds:
        assert len(ds) == 3
    assert _leftovers(path) == []


@pytest.mark.parametrize("exc", [RuntimeError, KeyboardInterrupt])
def test_failure_during_write_keeps_original(build_master, original, exc):
    path, before = original
    with pytest.raises(exc):
        build_master.write_atomically(path, _writer(3, fail_after=2, exc=exc), expected_count=3)
    assert path.read_bytes() == before
    assert _leftovers(path) == []


def test_failed_validation_keeps_original(build_master, original):
    path, before = original
    with pytest.raises(ValueError):
        build_master.write_atomically(path, _writer(2), expected_count=5)
    assert path.read_bytes() == before
    assert _leftovers(path) == []


def test_insufficient_space_refused_before_touching(build_master, original, monkeypatch, tmp_path):
    path, before = original
    monkeypatch.setattr(build_master.shutil, "disk_usage", lambda _: DiskUsage(100, 90, 10))
    with pytest.raises(OSError, match="Insufficient disk space"):
        build_master.build(tmp_path / "no_raw", tmp_path / "no_official", path, workers=1, overwrite=True)
    assert path.read_bytes() == before
    assert _leftovers(path) == []


def test_existing_output_refused_without_overwrite(build_master, original):
    path, before = original
    with pytest.raises(FileExistsError):
        build_master.preflight(path, overwrite=False, required_bytes=0)
    assert path.read_bytes() == before


def test_space_estimate_uses_existing_output(build_master, original):
    path, _ = original
    assert build_master.estimate_output_bytes(path.parent, path) == path.stat().st_size + build_master.SPACE_MARGIN_BYTES
