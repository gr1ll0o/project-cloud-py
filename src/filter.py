from datetime import datetime, timezone
from pathlib import Path
import json
import recon

HISTORY_DIR = Path(recon.RECON_DIRS[2]);
TEST_DATE = "2026-12-19T20:20:11.175Z";

def parseDate(date): return datetime.fromisoformat(date);

def filterByDate(date, use_tracked_at=False):
    if (use_tracked_at): key = "trackedAt";
    else: key = "modifiedTime";

    results = [];
    for file in HISTORY_DIR.glob("*.json"):
        with open(file, 'r', encoding="UTF-8") as f:
            data = json.load(f);

        for version, version_data in data.items():
            modifiedTime = parseDate(version_data.get(key));
            if (modifiedTime == parseDate(date)):
                results.append(version_data.get("path"));
    
    return results;

print(filterByDate(TEST_DATE, False));