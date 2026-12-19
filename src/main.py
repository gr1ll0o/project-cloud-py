import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import recon
from drive import download_file, get_drive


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
            new["trackedAt"] = datetime.now(timezone.utc).isoformat(
                timespec="milliseconds"
            ).replace("+00:00", "Z")

            with open(history, "w", encoding="utf-8") as f:
                json.dump({"0": new}, f, indent=4, ensure_ascii=False)

            continue

        with open(history, "r", encoding="utf-8") as f:
            actual = json.load(f)

        fresh = str(max(int(k) for k in actual))
        last = actual[fresh]
        changes = []

        if last["name"] != new["name"]:
            changes.append(f"renamed ({last['name']} -> {new['name']})")
        if last.get("size") != new.get("size"):
            changes.append(f"size changed ({last.get('size')} -> {new.get('size')})")
        if last["modifiedTime"] != new["modifiedTime"]:
            changes.append("modified")
        if last["parents"] != new["parents"]:
            changes.append("moved")

        if not changes:
            print(f"(I) ({new['name']}) Tracked & Up-to-date")
            continue

        print(f"(!) ({new['name']}) Changes detected:")
        for change in changes:
            print(f"    - {change}")

        next_version = str(int(fresh) + 1)

        version_path = download_file(
            drive,
            new["id"],
            new["mimeType"],
            version_dir / f"v{int(next_version):04d}{Path(new['name']).suffix}",
        )

        new["drivePath"] = new["path"]
        new["path"] = str(version_path.relative_to(files_dir))
        new["trackedAt"] = datetime.now(timezone.utc).isoformat(
            timespec="milliseconds"
        ).replace("+00:00", "Z")

        actual[next_version] = new

        with open(history, "w", encoding="utf-8") as f:
            json.dump(actual, f, indent=4, ensure_ascii=False)

        print(f"(I) New version registered ({next_version})")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
