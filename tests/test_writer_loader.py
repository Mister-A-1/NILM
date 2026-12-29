import h5py
import numpy as np
import pytest

from nilm_data import plaid_extractor as plaid
from nilm_data.hdf5_writer import MasterWriter
from nilm_data.loader import NILMDataset
from nilm_data.schema import SCHEMA_VERSION, Recording


@pytest.fixture(scope="module")
def sample(extractor, tmp_path_factory):
    picks = [(plaid.SUBMETERED, 1745), (plaid.SUBMETERED, 1876), (plaid.AGGREGATED, 0)]
    sources = [s for s in extractor.sources if (s.subset, s.record_id) in picks]
    recordings = [extractor.extract(s) for s in sources]
    path = tmp_path_factory.mktemp("master") / "sample.h5"
    with MasterWriter(path) as writer:
        for recording in recordings:
            writer.add(recording)
        writer.finalize({"test": True}, {"builder": "pytest"})
    return path, {r.name: r for r in recordings}


def test_roundtrip(sample):
    path, recordings = sample
    with NILMDataset(path) as ds:
        assert ds.schema_version == SCHEMA_VERSION
        assert ds.dataset_info == {"test": True}
        assert ds.recording_names() == sorted(recordings)
        assert len(ds) == 3
        for name, original in recordings.items():
            loaded = ds.recording(name)
            assert np.array_equal(loaded.voltage.view(np.uint64), original.voltage.view(np.uint64))
            assert np.array_equal(loaded.current.view(np.uint64), original.current.view(np.uint64))
            assert loaded.metadata == original.metadata
            assert len(loaded.appliances) == len(original.appliances)
            for a, b in zip(loaded.appliances, original.appliances):
                assert a.attrs == b.attrs
                assert a.on_indices.tolist() == b.on_indices.tolist()
                assert a.off_indices.dtype == np.int64
            assert ds.waveform_units(name) == {"voltage": "V", "current": "A"}


def test_filter(sample):
    path, _ = sample
    with NILMDataset(path) as ds:
        assert ds.filter(source_dataset="PLAID") == ds.recording_names()
        assert ds.filter(source_subset="aggregated") == ["recording_1877"]
        assert ds.filter(label="Blender") == ["recording_1876"]
        assert ds.filter(label="Fan") == ["recording_1877"]
        assert ds.filter(source_subset="aggregated", label="Blender") == []


def test_loader_is_read_only_and_closes(sample):
    path, _ = sample
    with NILMDataset(path) as ds:
        with pytest.raises(Exception):
            ds._h5.create_group("x")
    assert not ds._h5.id.valid


def test_writer_refuses_overwrite(sample):
    path, _ = sample
    with pytest.raises((FileExistsError, OSError)):
        MasterWriter(path)


def test_writer_enforces_required_fields(sample, tmp_path):
    _, recordings = sample
    real = recordings["recording_1745"]
    with MasterWriter(tmp_path / "bad.h5") as writer:
        with pytest.raises(ValueError):
            writer.add(Recording(1, real.voltage, real.current, {"source_dataset": "PLAID"}))


def test_waveform_storage(sample):
    path, _ = sample
    with h5py.File(path, "r") as h5:
        dataset = h5["recordings/recording_1745/voltage"]
        assert dataset.dtype == np.float64 and dataset.ndim == 1
        assert dataset.compression == "gzip" and dataset.compression_opts == 4 and dataset.shuffle
