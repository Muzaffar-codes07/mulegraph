"""python scripts/get_amlworld.py

Downloads AMLworld's HI-Small payments (476 MB) to data/amlworld/, for E5 (#79). It needs no login.
Never commit the file. Its licence and citation are in the README.
"""

import hashlib
import urllib.request
from pathlib import Path

URL = (
    "https://www.kaggle.com/api/v1/datasets/download/"
    "ealtman2019/ibm-transactions-for-anti-money-laundering-aml/HI-Small_Trans.csv"
)
SHA256 = "b19d39f515523373f991b689c07e11e7b0b95c17a2c27a87d91584ae16c5b040"
FILE = Path("data/amlworld/HI-Small_Trans.csv")


def main() -> None:
    if FILE.exists() and _sha256(FILE) == SHA256:
        print(f"{FILE} is already there")
        return
    FILE.parent.mkdir(parents=True, exist_ok=True)
    # Under another name until it is checked, so half a file never looks like the real one.
    part = FILE.with_suffix(".part")
    try:
        print(f"Downloading {URL}")
        urllib.request.urlretrieve(URL, part)
        found = _sha256(part)
        if found != SHA256:
            raise SystemExit(f"The file has SHA-256 {found}, but we expected {SHA256}. Try again.")
        part.replace(FILE)
    finally:
        part.unlink(missing_ok=True)
    print(f"Wrote {FILE}")


def _sha256(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


if __name__ == "__main__":
    main()
