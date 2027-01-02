from datetime import datetime, timezone
from pathlib import Path
from config import LOCAL_TZ, STORAGE_PATH
from color import Fore, Style
from main import find_accounts
from pypager import Pager, FormattedTextSource
from prompt_toolkit.formatted_text import ANSI
import json
import sys

FOLDER_ICON = "📁"
FILE_ICON = "📄"

def resolve_history_dir(account: str | None) -> Path:
    if account: return STORAGE_PATH / account / "history"
    if not STORAGE_PATH.is_dir(): raise ValueError(f"{Fore.RED}(!) There's no recon directory: {STORAGE_PATH}")

    accounts = sorted(p.name for p in STORAGE_PATH.iterdir() if p.is_dir())

    if len(accounts) == 1: return STORAGE_PATH / accounts[0] / "history"
    if not accounts: raise ValueError(f"{Fore.RED}(!) There are no accounts in {STORAGE_PATH}.")

    raise ValueError(f"{Fore.YELLOW}There's more than one account ({', '.join(accounts)}), use --account <permissionId>.")

def from_iso(value: str) -> datetime:
    try: return datetime.fromisoformat(value.strip().replace(" ", "T").replace("Z", "+00:00"))
    except ValueError: raise ValueError(f"{Fore.RED}(!) Invalid date: '{value}'. Use YYYY-MM-DD o YYYY-MM-DDTHH:MM") from None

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

def snap_results(query: str, use_tracked_at: bool = True, history_dir: Path | None = None) -> list[dict]:
    global key
    if history_dir is None: raise ValueError(f"{Fore.RED}(!) The account history directory is missing.")

    # trackedAt: 
    key = "trackedAt" if use_tracked_at else "modifiedTime"

    query = query.strip();
    has_time = ("T" in query or " " in query or ":" in query);
    if has_time: target_time = parse_time(query)
    else: target_day = parse_day(query)

    results = []
    for file in history_dir.glob("*.json"):
        data = json.loads(file.read_text(encoding="utf-8"))

        chosen_version = None
        chosen_data = None

        for version in sorted(data, key=int):
            version_data = data[version]
            stamp = event_time(version_data, key)
            in_range = (stamp <= target_time if has_time else stamp.astimezone(LOCAL_TZ).date() <= target_day)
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
    lines: list[str] = []

    def walk(current: dict, prefix: str = "") -> None:
        folders = sorted(current["folders"].items(), key=lambda item: item[0].casefold())
        files = sorted(current["files"], key=lambda item: item["name"].casefold())

        entries = [("folder", name, child) for name, child in folders]
        entries += [("file", file["name"], file) for file in files]

        for index, (kind, name, data) in enumerate(entries):
            last = index == len(entries) - 1
            branch = "└── " if last else "├── "
            child_prefix = prefix + ("    " if last else "│   ")

            if kind == "folder":
                lines.append(f"{prefix}{branch}{Style.BRIGHT}{Fore.YELLOW}{FOLDER_ICON} {name}{Style.RESET_ALL}")
                walk(data, child_prefix)
            else: lines.append(f"{prefix}{branch}{FILE_ICON} {name}")

    walk(node, "  " * depth)
    return lines

def format_snapshot(tree: dict, label: str, mode) -> str:
    body = render_tree(tree)
    total = count_tree(tree)

    return "\n".join([f"{Fore.CYAN}[SNAPSHOT: {label}, {mode}]{Style.RESET_ALL}",*body,"",f"{Style.DIM}[{total} resultados]{Style.RESET_ALL}"])

def page_output(text: str) -> None:
    if (not sys.stdout.isatty()): print(text);return

    pager = Pager()
    pager.add_source(FormattedTextSource(ANSI(text)))
    pager.run()
    print(text)

def snap(account, query, tracked):
    """Make a snap"""
    acc = find_accounts(account)
    history_dir = resolve_history_dir(acc[0]['permissionId'])
    if not history_dir.is_dir(): raise ValueError(f"{Fore.RED}(!) There is no history: {history_dir}")

    results = snap_results(query, tracked, history_dir=history_dir)
    tree = build_tree(results)

    if (tracked): output = format_snapshot(tree, query, "recon-tracked")
    else: output = format_snapshot(tree, query, "drive-modified")

    # Path("RESPONSE.txt").write_text(output + "\n", encoding="utf-8")
    page_output(output)