import sys
import recon
from drive import get_drive
from pathlib import Path
import json

"""
    mimeType, parents, size, id, name, modifiedTime, path
"""

def main():
    drive = get_drive()

    if not recon.setup():
        print("(!) Cannot setup recon system", file=sys.stderr)
        return 1

    print("(I) Recon started.")
    result = recon.scan(drive)

    for new in result["files"]:
        history = Path(f'./recon/history/{new["id"]}.json')

        if (not history.is_file()):
            print(f"(!) Tracking new file: {new['name']}")
            with open(history, 'w', encoding='utf-8') as f:
                json.dump({"0": new}, f, indent=4, ensure_ascii=False)
        else:
            with open(history, 'r', encoding='utf-8') as f:
                actual = json.load(f) # Actual state

            changes = [];
            fresh = str(len(actual) - 1);
            if actual[fresh]["name"] != new["name"]:
                changes.append(f"renamed ({actual[fresh]['name']} -> {new['name']})");
            if actual[fresh]["size"] != new["size"]:
                changes.append(f"size changed ({actual[fresh]['size']} -> {new['size']})");
            if actual[fresh]["modifiedTime"] != new["modifiedTime"]: 
                changes.append("modified");
            if actual[fresh]["parents"] != new["parents"]:
                changes.append("moved");

            if changes:
                print(f"(!) ({new['name']}) Changes detected:");
                for change in changes: print(f"    - {change}");

                next_version = str(int(fresh) + 1)
                actual[next_version] = new

                with open(history, 'w', encoding='utf-8') as f:
                    json.dump(actual, f, indent=4, ensure_ascii=False)

                print(f"(I) New version registered ({next_version})")
            else:
                print(f"(I) ({new['name']}) Tracked & Up-to-date");

    return 0

if __name__ == "__main__":
    raise SystemExit(main())