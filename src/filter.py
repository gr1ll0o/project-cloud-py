from datetime import datetime, timezone
from pathlib import Path
import json
import recon

HISTORY_DIR = Path(recon.RECON_DIRS[2]);
TEST = "2026-12-19T20:03:49.041Z";

def normalize_raw(value): return value.strip().replace(" ", "T").removesuffix("Z");
def raw_matches(stored, query): return normalize_raw(stored).startswith(normalize_raw(query));
def parse_day(value: str): return datetime.fromisoformat(value.replace("Z", "+00:00")).date();

def filterResults(date, query="raw", use_tracked_at=False):
    key = "trackedAt" if use_tracked_at else "modifiedTime";
    if query == "date": target_day = parse_day(date);
    elif query == "month":
        target_year = datetime.now(timezone.utc).year;
        target_month = int(date);
    elif query != "raw": raise ValueError(f"Modo inválido: {query}");

    results = [];
    for file in HISTORY_DIR.glob("*.json"):
        with (open(file, "r", encoding="utf-8") as f): data = json.load(f);

        for version, version_data in data.items():
            value = version_data.get(key);
            day = parse_day(value);

            if query == "raw" and raw_matches(value, date): results.append(version_data.get("path"));
            elif query == "date" and day == target_day: results.append(version_data.get("path"));
            elif query == "month" and (day.year, day.month) == (target_year, target_month):
                results.append(version_data.get("path"));
    
    return results;

print(filterResults(TEST, "raw", True));