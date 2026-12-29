# NILM Master Dataset Specification

## 1. Project Objective

Create a standardized HDF5 dataset from PLAID recordings
for our event-based Non-Intrusive Load Monitoring project.

The dataset will eventually support:

- Electrical event detection.
- Appliance signature extraction.
- KNN classification.
- Random Forest classification.
- Future integration of our own ESP32 recordings.

## 2. Source Dataset

Current source: PLAID only.

COOLL is currently inaccessible and must not be included.

Inspect the actual PLAID files and official documentation
before designing the extraction process.

Do not assume that every recording contains identical
metadata or measurements.

## 3. Required Recording Information

Where available, preserve:

- Voltage waveform.
- Current waveform.
- Sampling rate.
- Mains frequency.
- Appliance type/label.
- Appliance model or make.
- Recording identifier.
- Original filename.
- Source dataset.
- Any additional original metadata.

Missing information must remain explicitly missing.
Never fabricate values.

## 4. Data Preservation

- Preserve original waveform values.
- Preserve original sampling rates.
- Preserve original recording frequency information.
- Never overwrite or modify raw files.
- Do not resample, normalize, filter or transform
  waveforms during Phase 1.
- Do not generate synthetic recordings.
- Do not silently remove incomplete recordings.

## 5. Master HDF5 Structure

Use a recording-oriented structure:

nilm_master.h5

metadata/
dataset_info
schema_version
creation_info

recordings/
recording_0001/
voltage
current
metadata/

    recording_0002/
        voltage
        current
        metadata/

Every recording must retain its own metadata.

Use a consistent schema while allowing optional
source-specific metadata.

## 6. Future Compatibility

The schema should support future additions:

- Our own ESP32 recordings.
- Other public NILM datasets.
- Different sampling rates.
- Different mains frequencies.

Do not implement these future integrations now.

## 7. Phase 1 Exclusions

Do not implement:

- Feature extraction.
- Event detection.
- Appliance classification.
- Machine learning.
- Signal filtering.
- Resampling.
- Real-time acquisition.

## 8. Validation Requirements

Verify:

- Number of source recordings versus extracted recordings.
- Voltage and current dimensions.
- Waveform values against original files.
- Sampling rates.
- Appliance labels.
- Metadata completeness.
- HDF5 readability.

## 9. Final Deliverables

1. PLAID extraction script.
2. Master HDF5 dataset.
3. Reusable HDF5 loader.
4. Automated validation tests.
5. Brief dataset inspection report.
6. Brief final validation report.
