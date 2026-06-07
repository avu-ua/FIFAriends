import json
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd


def main():
    source = Path(sys.argv[1])
    destination = Path(sys.argv[2])
    schedule = pd.read_excel(source)
    zurich = ZoneInfo("Europe/Zurich")
    rows = []

    for _, row in schedule.iterrows():
        date = pd.Timestamp(row["kick-off date (CET)"]).date()
        time = pd.to_datetime(str(row["kick-off time (CET)"])).time()
        kickoff = pd.Timestamp.combine(date, time).to_pydatetime().replace(tzinfo=zurich)
        rows.append(
            {
                "kickoff": kickoff.isoformat(),
                "home": str(row["Team 1"]).strip(),
                "away": str(row["Team 2"]).strip(),
                "country": str(row["hosting country"]).strip(),
                "stadium": str(row["hosting stadium"]).strip(),
            }
        )

    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(
        json.dumps(rows, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {len(rows)} venue records to {destination}.")


if __name__ == "__main__":
    main()
