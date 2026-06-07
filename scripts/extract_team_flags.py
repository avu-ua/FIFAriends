import json
import re
import sys
import unicodedata
from pathlib import Path

import pandas as pd


def normalize(value):
    value = unicodedata.normalize("NFKD", str(value))
    value = value.encode("ascii", "ignore").decode().casefold()
    return re.sub(r"[^a-z0-9]", "", value)


def main():
    source = Path(sys.argv[1])
    destination = Path(sys.argv[2])
    teams = pd.read_excel(source)
    mapping = {
        normalize(row["Country"]): {
            "country": str(row["Country"]).strip(),
            "small": str(row["FlagCDN 48x36"]).strip(),
            "large": str(row["FlagCDN 256x192"]).strip(),
        }
        for _, row in teams.iterrows()
    }
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(
        json.dumps(mapping, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {len(mapping)} team flag records to {destination}.")


if __name__ == "__main__":
    main()
