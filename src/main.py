
import json
import sys
import recon
from datetime import datetime, timezone
from pathlib import Path
from drive import download_file, get_drive
import os

def save_history(path: Path, history: dict) -> None:
    temp_path = path.with_suffix(".tmp")

    try:
        with temp_path.open("w", encoding="utf-8") as file:
            json.dump(history, file, indent=4, ensure_ascii=False)
            file.flush()
            os.fsync(file.fileno())

        os.replace(temp_path, path)
    finally:
        if temp_path.exists(): temp_path.unlink()

def main():
    drive = get_drive()

    if not recon.setup():
        print("(!) Cannot setup recon system", file=sys.stderr)
        return 1

    print("(I) Recon started.")
    
    result = recon.scan(drive)
    files_dir = recon.RECON_DIRS[1]
    history_dir = recon.RECON_DIRS[2]

    for new in result["files"]:
        history = history_dir / f'{new["id"]}.json'
        version_dir = files_dir / new["id"]
        version_dir.mkdir(parents=True, exist_ok=True)

        if not history.is_file():
            print(f"(!) Tracking new file: {new['name']}")

            version_path = download_file(
                drive,
                new["id"],
                new["mimeType"],
                version_dir / f"v0000{Path(new['name']).suffix}",
            )

            new["drivePath"] = new["path"]
            new["path"] = str(version_path.relative_to(files_dir))
            new["trackedAt"] = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")

            save_history(history, {"0": new})

            continue

        with open(history, "r", encoding="utf-8") as f: actual = json.load(f)

        fresh = str(max(int(k) for k in actual));
        last = actual[fresh];
        changes = [];

        if last["name"] != new["name"]: changes.append(f"renamed ({last['name']} -> {new['name']})");
        if last.get("size") != new.get("size"): changes.append(f"size changed ({last.get('size')} -> {new.get('size')})");
        if last["modifiedTime"] != new["modifiedTime"]: changes.append("modified");
        if last["parents"] != new["parents"]: changes.append("moved");
        if last.get("del", False): changes.append("restored");

        if not changes:
            print(f"(I) ({new['name']}) Tracked & Up-to-date")
            continue

        print(f"(!) ({new['name']}) Changes detected:")
        for change in changes: print(f"    - {change}")

        next_version = str(int(fresh) + 1);
        version_path = download_file(
            drive,
            new["id"],
            new["mimeType"],
            version_dir / f"v{int(next_version):04d}{Path(new['name']).suffix}",
        )

        new["drivePath"] = new["path"]
        new["path"] = str(version_path.relative_to(files_dir))
        new["trackedAt"] = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")

        actual[next_version] = new
        save_history(history, actual)

        print(f"(I) New version registered ({next_version})")

    current_ids = {item["id"] for item in result["files"]}

    for history in history_dir.glob("*.json"): 
        file_id = history.stem
        if file_id in current_ids: continue

        with open(history, "r", encoding="utf-8") as f: actual = json.load(f);
        fresh = str(max(int(k) for k in actual));
        last = actual[fresh];

        if last.get("del", False): continue;

        deleted = {**last, "del": True};
        deleted["trackedAt"] = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z");
        actual[str(int(fresh) + 1)] = deleted;

        save_history(history, actual)

        print(f"(!) Deletion detected: {last['name']}");

    return 0

if __name__ == "__main__":
    raise SystemExit(main())