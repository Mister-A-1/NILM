from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "datasets" / "raw" / "plaid"
OFFICIAL_DIR = ROOT / "datasets" / "reference" / "plaid_figshare_10084619_v2"
MASTER_PATH = ROOT / "datasets" / "processed" / "nilm_master.h5"


@pytest.fixture(scope="session")
def extractor():
    from nilm_data.plaid_extractor import PlaidExtractor

    return PlaidExtractor(RAW_DIR, OFFICIAL_DIR)
