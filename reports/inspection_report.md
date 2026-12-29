# PLAID Inspection Report (Phase 1)

## Source

- Dataset: PLAID 2018, figshare article 10084619 v2, DOI 10.6084/m9.figshare.10084619.v2.
- Paper: Medico R. et al., "A voltage and current measurement dataset for plug load appliance identification in households", Scientific Data 7, 49 (2020), doi:10.1038/s41597-020-0389-7 (article CC BY 4.0; the figshare API record states no dataset licence).
- Local files (`datasets/raw/plaid/`, read-only): `submetered_new/1..1876.csv`, `aggregated/0..575.csv`, `plaid_new_.hdf5` (6 994 155 704 bytes). 2453 files, 15 213 320 801 bytes.
- Official online metadata (`metadata_submetered.json`, `metadata_aggregated.json`) downloaded from the same figshare article to `datasets/reference/plaid_figshare_10084619_v2/` (md5 verified against figshare).

## Measurements

- CSV: no header, column 1 = current (A), column 2 = voltage (V), LF line endings, plain decimal notation.
- `plaid_new_.hdf5`: groups `submetered/` (keys 1..1876) and `aggregated/` (keys 0..575), each a float64 `(N, 2)` dataset `[current, voltage]` with a JSON string attribute `metadata`. CSV and HDF5 record IDs match 1:1.
- HDF5 samples differ from correctly rounded CSV values by up to 2 ULP (max abs diff 2.84e-14; e.g. `135.3386451` vs `135.33864509999998`); waveforms are therefore taken from the CSV files.
- Sampling frequency: `"30000Hz"` in all 2452 records. Mains frequency is not recorded (US, nominal 60 Hz).
- Lengths: submetered 0.70 s - 20.92 s, aggregated 10 s - 30 s; 436 995 496 samples per channel in total; `instances.length` agrees with the sample count to within its 2-decimal rounding for all records.

## Labels and metadata

- Submetered (1876, single appliance): 16 types in `appliance.type`. Fields: `appliance.{brand,current,load,manufacture_year,model_number,status,type,voltage,wattage}` + `appliance.notes` (IDs 1-1744) or `appliance.appliance_notes` (IDs 1745-1876); `header.{collection_time,notes,sampling_frequency}`, `instances.length`, `location`. Many fields are empty strings.
- Collection campaigns: July 2013 (IDs 1-1026, note "some instances are not well calibrated, meta data are not complete"), December 2014 (718), August 2017 (132).
- Aggregated (576, multi appliance): `{"id", "meta": {appliances[], header, instances{length,status}, location}}`; 2-4 appliances per record (13 types, 1305 appliance entries); per appliance `on`/`off` sample-index strings such as `"[41149]"`, `"[ 40178 225669]"`, `"[]"`.

## Issues found

| Issue | Records |
|---|---|
| ON/OFF index >= recording length | 44 aggregated (IDs 355-414 subset, 448, 457, 464, 465, 466, 470) |
| `instances.status` on/off token counts differ from marker counts | 212 aggregated |
| Empty `off` marker `"[]"` | 1 aggregated |
| Local metadata differs from online `metadata_aggregated.json` | 149 aggregated (IDs 325-473); each local entry equals the online entry of a different key, i.e. the online file looks permuted |
| Aggregated ID 0 absent from online JSON | 1 |
| Submetered local vs online metadata | identical for all 1876 |
| Aggregated `load` field | unreliable (documented decision; kept verbatim) |

All issues are preserved and flagged; no record is removed or altered.

## Open discrepancies with the paper abstract

- The abstract reports 17 submetered appliance types and 1314 aggregated records; the local files contain 16 distinct submetered `appliance.type` strings and 576 aggregated recordings (1305 appliance entries, 13 types). The local record counts match the figshare v2 metadata JSON files (1876 submetered, 575 aggregated keys + local ID 0); the cause of the difference is not documented locally and was not resolved.
