from datetime import datetime, timezone
from pathlib import Path
from config import LOCAL_TZ, RECON_HOME_PATH
from color import Fore, Style
import json
import argparse

def resolve_history_dir(account: str | None) -> Path:
    if account: return RECON_HOME_PATH / account / "history"
    if not RECON_HOME_PATH.is_dir(): raise ValueError(f"{Fore.RED}(!) There's no recon directory: {RECON_HOME_PATH}")

    accounts = sorted(p.name for p in RECON_HOME_PATH.iterdir() if p.is_dir())

    if len(accounts) == 1: return RECON_HOME_PATH / accounts[0] / "history"
    if not accounts: raise ValueError(f"{Fore.RED}(!) There are no accounts in {RECON_HOME_PATH}.")

    raise ValueError(f"{Fore.YELLOW}There's more than one account ({', '.join(accounts)}), use --account <permissionId>.")

def from_iso(value: str) -> datetime:
    try: return datetime.fromisoformat(value.strip().replace(" ", "T").replace("Z", "+00:00"))
    except ValueError: raise ValueError(f"{Fore.RED}(!) Invalid date: '{value}'. Usá YYYY-MM-DD o YYYY-MM-DDTHH:MM") from None

def parse_time(value: str) -> datetime:
    dt = from_iso(value)
    if dt.tzinfo is None: dt = dt.replace(tzinfo=LOCAL_TZ)
    return dt.astimezone(timezone.utc)

def parse_day(value: str):
    dt = from_iso(value)
    if dt.tzinfo is None: return dt.date()
    return dt.astimezone(LOCAL_TZ).date()

def to_local(value: str) -> str: return parse_time(value).astimezone(LOCAL_TZ).isoformat(timespec="milliseconds")

def event_time(version_data: dict, key: str) -> datetime:
    stamp = version_data.get("trackedAt") if version_data.get("del", False) else version_data.get(key)
    if not stamp: stamp = version_data.get("trackedAt") or version_data.get("modifiedTime")
    return parse_time(stamp)

def filter_results(query: str, mode: str = "date", use_tracked_at: bool = True, history_dir: Path | None = None) -> list[dict]:
    if history_dir is None: raise ValueError(f"{Fore.RED}(!) The account history directory is missing.")
    key = "trackedAt" if use_tracked_at else "modifiedTime"

    if mode == "date": target_day = parse_day(query)
    elif mode == "datetime": target_time = parse_time(query)
    else: raise ValueError(f"{Fore.RED}(!) Invalid mode: {mode}")

    results = []
    for file in history_dir.glob("*.json"):
        data = json.loads(file.read_text(encoding="utf-8"))

        chosen_version = None
        chosen_data = None

        for version in sorted(data, key=int):
            version_data = data[version]
            stamp = event_time(version_data, key)
            in_range = (stamp.astimezone(LOCAL_TZ).date() <= target_day if mode == "date" else stamp <= target_time)
            if in_range:
                chosen_version = version
                chosen_data = version_data

        if chosen_data is None or chosen_data.get("del", False): continue

        results.append({"version": chosen_version, **chosen_data})

    return results

def build_tree(results: list[dict]) -> dict:
    tree = {"files": [], "folders": {}}

    for result in results:
        parts = result["drivePath"].split("/")
        node = tree

        for folder in parts[:-1]: node = node["folders"].setdefault(folder, {"files": [], "folders": {}})

        node["files"].append({
            "name": parts[-1],
            "id": result["id"],
            "version": result["version"],
            "path": result["path"],
            "modifiedTime": to_local(result["modifiedTime"]),
        })

    return tree

def count_tree(node: dict) -> int: return len(node["files"]) + sum(count_tree(child) for child in node["folders"].values())

def render_tree(node: dict, depth: int = 0) -> list[str]:
    lines = []
    prefix = "  L " * depth

    for folder, child in node["folders"].items():
        lines.append(f"{prefix} {folder}")
        lines.extend(render_tree(child, depth + 1))
    for file in node["files"]: lines.append(f"{prefix} {file['name']}")

    return lines

def format_snapshot(tree: dict, label: str) -> str:
    body = render_tree(tree)
    lines = [f"[SNAPSHOT: {label}]", *body, f"\n[{count_tree(tree)} resultados]"]
    return "\n".join(lines)

def main():
    parser = argparse.ArgumentParser(description="Filter and search motor for Recon")
    parser.add_argument("account", help="account permissionId")
    parser.add_argument("query", help="query based in mode")
    parser.add_argument("--mode", "-m", help="date (YYYY-MM-DD) or datetime (DEFAULT, YYYY-MM-DDTHH:MM)", default="datetime")
    args = parser.parse_args()

    try:
        history_dir = resolve_history_dir(args.account)
        if not history_dir.is_dir(): raise ValueError(f"{Fore.RED}(!) There is no history: {history_dir}")

        query = args.query
        mode = args.mode

        results = filter_results(query, mode, use_tracked_at=True, history_dir=history_dir)
    except ValueError as exc:
        print(f"{Fore.RED}(!) {exc}")
        return

    tree = build_tree(results)
    output = format_snapshot(tree, mode)

    Path("RESPONSE.txt").write_text(output + "\n", encoding="utf-8")
    print(output)

if __name__ == "__main__":
    main()