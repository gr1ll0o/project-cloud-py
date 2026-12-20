from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo
import json
import recon
from config import LOCAL_TZ

HISTORY_DIR = Path(recon.RECON_DIRS[2]);
TEST = "2026-12-19T20:03:49.041Z";

def from_iso(value: str):
    try:
        return datetime.fromisoformat(value.strip().replace(" ", "T").replace("Z", "+00:00"));
    except ValueError:
        raise ValueError(f"Fecha inválida: '{value}'. Usá YYYY-MM-DD o YYYY-MM-DDTHH:MM") from None;

def parse_time(value: str):
    dt = from_iso(value);
    if dt.tzinfo is None: dt = dt.replace(tzinfo=LOCAL_TZ);
    return dt.astimezone(timezone.utc);

def parse_day(value: str):
    dt = from_iso(value);
    if dt.tzinfo is None: return dt.date();
    return dt.astimezone(LOCAL_TZ).date();

def to_local(value: str): return parse_time(value).astimezone(LOCAL_TZ).isoformat(timespec="milliseconds");

def count_tree(node):
    total = len(node["files"]);
    for child in node["folders"].values(): total += count_tree(child);
    return total;

def render_tree(node, depth=0):
    global d
    lines = [];
    prefix = "  L " * depth;

    if depth == 0: lines.append(f"[SNAPSHOT: {d}]");
    for folder, child in node["folders"].items():
        lines.append(f"{prefix} {folder}");
        lines.extend(render_tree(child, depth + 1));
    for file in node["files"]:
        lines.append(f"{prefix} {file['name']}");
    if depth == 0: lines.append(f"[{count_tree(node)} resultados]")

    return lines

def build_version(results):
    tree = {"files": [], "folders": {}}

    for result in results:
        parts = result["drivePath"].split("/")
        node = tree

        for folder in parts[:-1]:
            node = node["folders"].setdefault(folder, {"files": [], "folders": {}})

        node["files"].append({
            "name": parts[-1],
            "id": result["id"],
            "version": result["version"],
            "path": result["path"],
            "modifiedTime": to_local(result["modifiedTime"]),
        })

    lines = render_tree(tree);
    Path("RESPONSE.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines));

    return tree

def event_time(version_data, key):
    stamp = version_data.get("trackedAt") if version_data.get("del", False) else version_data.get(key);
    if not stamp: stamp = version_data.get("trackedAt") or version_data.get("modifiedTime");
    return parse_time(stamp);

def filterResults(date, query="date", use_tracked_at=True):
    key = "trackedAt" if use_tracked_at else "modifiedTime";

    if query == "date": target_day = parse_day(date);
    elif query == "datetime": target_time = parse_time(date);
    else: raise ValueError(f"Modo inválido: {query}");

    results = [];
    for file in HISTORY_DIR.glob("*.json"):
        with (open(file, "r", encoding="utf-8") as f): data = json.load(f);

        chosen_version = None;
        chosen_data = None;

        for version in sorted(data, key=int):
            version_data = data[version];
            stamp = event_time(version_data, key);
            if query == "date": in_range = stamp.astimezone(LOCAL_TZ).date() <= target_day;
            else: in_range = stamp <= target_time;

            if in_range:
                chosen_version = version;
                chosen_data = version_data;

        if chosen_data is None: continue;
        if chosen_data.get("del", False): continue;

        results.append({"version": chosen_version, **chosen_data});

    return build_version(results);

def main():
    d = input("Date?> ")
    q = input("Query (date/datetime)?> ")

    try:
        filterResults(d, q, True)
    except ValueError as exc:
        print(f"(!) {exc}")

if __name__ == "__main__":
    main()