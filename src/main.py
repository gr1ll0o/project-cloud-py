from datetime import datetime, timezone
from pathlib import Path
from drive import download_file, get_drive, get_authenticated_client
from auth import get_accounts, remove_account
from googleapiclient.errors import HttpError
from color import Fore, Style
from config import FIRST_TIME, set_config, get_config, BOOL_VALUES, VERSION, STORAGE_PATH
from typing import Any
import sys
import os
import shutil
import argparse
import json
import recon
import snap

def first_time():
    print(f"{Fore.CYAN}(I) Welcome! It looks like this is your first time using the system. Link your account below to begin the recon process. ")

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

class ReconTransaction:
    """Registra los cambios de una ejecución para poder revertirlos si falla."""

    def __init__(self, temp_dir: Path):
        self.temp_dir = temp_dir
        self.backup_dir = temp_dir / ".rollback"
        self._backups: list[tuple[Path, Path]] = []
        self._touched: list[Path] = []
        self._prepared: set[Path] = set()
        self._created_dirs: list[Path] = []

    def ensure_dir(self, path: Path) -> None:
        missing: list[Path] = []
        current = path
        while not current.exists():
            missing.append(current)
            if current.parent == current: break
            current = current.parent

        for directory in reversed(missing):
            directory.mkdir()
            self._created_dirs.append(directory)

    def prepare_file(self, path: Path) -> None:
        path = Path(path)
        if path in self._prepared: return

        if path.exists():
            self.backup_dir.mkdir(parents=True, exist_ok=True)
            backup_path = self.backup_dir / f"{len(self._backups):06d}"
            os.replace(path, backup_path)
            self._backups.append((path, backup_path))

        self._prepared.add(path)
        self._touched.append(path)

    def rollback(self) -> None:
        for path in self._touched:
            if path.is_file() or path.is_symlink(): path.unlink(missing_ok=True)
        for original, backup in reversed(self._backups):
            original.parent.mkdir(parents=True, exist_ok=True)
            os.replace(backup, original)

        if self.backup_dir.exists(): shutil.rmtree(self.backup_dir, ignore_errors=True)

        for directory in reversed(self._created_dirs): shutil.rmtree(directory, ignore_errors=True)


##########################################

def is_not_found(exc: BaseException) -> bool: return isinstance(exc, HttpError) and int(getattr(exc.resp, "status", 0)) == 404

def cmd_add_account(args): get_authenticated_client("new")

def cmd_scan(args):
    if (FIRST_TIME): first_time()

    #! get auth drive, depends of an argument
    if args.account:
        founded = find_accounts(args.account)
        if (not founded): raise SystemExit(f"{Fore.RED}(!) Account not found.")
        drive = get_drive(founded[0]['permissionId'])
    else: drive = get_drive()

    #! get basic info
    about = drive.about().get(fields="user(emailAddress,displayName,permissionId,photoLink,kind)").execute()["user"]
    print(f"(I) Account: {Style.BRIGHT}{about['displayName']} ({about['emailAddress']})\n")

    #! wake up, recon...
    if not recon.setup(about["permissionId"]):
        print("\n" + Fore.RED + "(!) Cannot setup recon system", file=sys.stderr)
        return 1

    print(f"{Fore.GREEN}(I) Recon woke up.") #* success!

    result = recon.scan(drive) # [[dirs], [files]]
    files_dir, history_dir = recon.get_account_dirs(about["permissionId"])
    temp_dir = files_dir / ".temp"
    
    #! start transaction (temp, atomicity downloads) and stats
    tx = ReconTransaction(temp_dir)

    added = 0; changed = 0 ; erased = 0 ; restored = 0 ; not_found = 0
    current = "startup"; 
    pending = [];deletions = [];

    #! begin scan
    print(f"-----------------------------")
    print(f"{Fore.BLUE}(I) All set. Starting scan...")
    print(f"-----------------------------")

    try:
        global history
        count = 0;
        for new in result["files"]:
            count+=1
            history = history_dir / f'{new["id"]}.json'
            current = f"history {history.name}"
            version_dir = files_dir / new["id"]

            if not history.is_file():
                # DEBUG: to show mimeType, add -> {new['mimeType']}
                print(f"(!) ({count}/{len(result["files"])}) {Fore.BLUE}Tracking new file:{Fore.RESET} {new['name']}")
                # print(version_dir / f"v0000{Path(new['name']).suffix}")

                target_path = version_dir / f"v0000{Path(new['name']).suffix}"
                pending.append((new, history, version_dir, target_path, None, "0"))
                added += 1;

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
                print(f"(I) ({count}/{len(result["files"])}) {Fore.GREEN}Tracked & Up-to-date{Fore.RESET}: {new['name']}")
                continue

            print(f"\n{Fore.YELLOW}(!) ({count}/{len(result["files"])}) ({new['name']}) Changes detected:")
            for change in changes: 
                if (change == "restored"): restored += 1;
                print(f"    - {change}")

            next_version = str(int(fresh) + 1);
            target_path = version_dir / f"v{int(next_version):04d}{Path(new['name']).suffix}"
            pending.append((new, history, version_dir, target_path, actual, next_version))
            changed += 1;        
        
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
            deletions.append((history, actual));

            print(f"{Fore.YELLOW}(!) Deletion detected: {last['name']}");
            erased += 1;

        parts = []
        if (added > 0): parts.append(f"{added} new file(s)");
        if (changed > 0): parts.append(f"{changed} file(s) changed");
        if (restored > 0): parts.append(f"{restored} file(s) restored");
        if (erased > 0): parts.append(f"{erased} file(s) erased");
        if (not_found > 0): parts.append(f"{not_found} file(s) not found and ignored");
        final_msg = f" {', '.join(parts)}." if parts else " nothing changed.";

        print(f"\n--------------------------------------------------------");
        print(f"(I) {Fore.GREEN}Done scanning{Fore.RESET}:{Style.BRIGHT}{final_msg}")
        print(f"(I) Creating new version automatically...") if (args.y and final_msg != " nothing changed.") else ()
        print(f"--------------------------------------------------------");
        if (FIRST_TIME): set_config("general.first_time", False)
        if (final_msg == " nothing changed."): return 0

        #! CONFIRMATION
        if (not args.y):
            if (not confirm(f"{Fore.YELLOW}(?) Do you want to apply these changes and create a new version? (y/n): ")):
                try: tx.rollback()
                except Exception as rollback_exc: print(f"{Fore.RED}(!) Rollback failed: {rollback_exc}", file=sys.stderr)
                else: print(f"{Fore.BLUE}(I) Rollback complete: all changes reverted.", file=sys.stderr)

                if os.path.isdir(temp_dir): shutil.rmtree(temp_dir)
                return 0

        #! ---------- DOWNLOAD SEQUENCE ONCE CONFIRM ----------

        tx.ensure_dir(temp_dir)
        temp_dir.chmod(0o700)

        count = 0;
        for new, history, version_dir, target_path, actual, next_version in pending:
            print();count += 1;
            current = f"history {history.name}"
            tx.ensure_dir(version_dir)
            try:
                version_path = download_file(
                    drive, new["id"], new["mimeType"],
                    target_path, temp_dir,
                    count, len(pending),
                    tx.prepare_file
                )
            except HttpError as exc:
                if not is_not_found(exc): raise
                print(f'{Fore.YELLOW}(!) ({exc.resp.status}) File not found: {Style.BRIGHT}"{new["name"]}"{Style.NORMAL}. Ignoring...')
                not_found += 1;
                if actual is None:
                    added -= 1;
                    try: version_dir.rmdir()
                    except OSError: pass
                else: changed -= 1;
                continue

            new["drivePath"] = new["path"]
            new["path"] = str(version_path.relative_to(files_dir))
            new["trackedAt"] = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")

            tx.prepare_file(history)
            if actual is None:
                save_history(history, {"0": new})
            else:
                actual[next_version] = new
                save_history(history, actual)
                print(f"{Fore.BLUE}(I) New version registered ({next_version})")

        for history, actual in deletions:
            current = f"history {history.name}"
            tx.prepare_file(history)
            save_history(history, actual)

        #! succesfully
        if os.path.isdir(temp_dir): shutil.rmtree(temp_dir)
        if (FIRST_TIME): set_config("general.first_time", False)
    except BaseException as exc:
        if isinstance(exc, HttpError):
            status = getattr(getattr(exc, "resp", None), "status", None)
            reason = exc._get_reason() or str(exc)
            detail = f"({status}) " if status is not None else ""
        else:
            reason = str(exc)
            detail = ""
        print(f"\n" + Fore.RED + f"(!) {detail}Failure while processing {current}: {reason}", file=sys.stderr)
        
        try: tx.rollback()
        except Exception as rollback_exc: print(f"{Fore.RED}(!) Rollback failed: {rollback_exc}", file=sys.stderr)
        else: print(f"{Fore.BLUE}(I) Rollback complete: all changes reverted.", file=sys.stderr)

        if isinstance(exc, Exception): return 1
        raise

    #! bring final info
    parts = []
    if (added > 0): parts.append(f"{added} new file(s)");
    if (changed > 0): parts.append(f"{changed} file(s) changed");
    if (restored > 0): parts.append(f"{restored} file(s) restored");
    if (erased > 0): parts.append(f"{erased} file(s) erased");
    if (not_found > 0): parts.append(f"{not_found} file(s) not found and ignored");
    final_msg = f" {', '.join(parts)}." if parts else " nothing changed.";
    
    print(f"\n------------ {Fore.BLUE}[{datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")}]{Fore.RESET} ------------------");
    print(f"{Fore.GREEN}(I) Succesfull Update:{Fore.RESET}{Style.BRIGHT}{final_msg}");
    print(f"--------------------------------------------------------");

    return 0

def confirm(message):
    if (str(input(message)).lower() == "y"): return True
    else: return False

def parse_bool(value):
    if (value.lower() == "true"): return True
    if (value.lower() == "false"): return False
    else: raise SystemExit(F"{Fore.RED}(!) Invalid value: Not a boolean.")

def find_accounts(query: str) -> list[dict[str, Any]]:
    q = query.strip().lower()
    return [
        user for user in get_accounts() if q in user["permissionId"].lower()
        or q in user["displayName"].lower() or q in user["emailAddress"].lower()
    ]

def cmd_version(args):
    print(f"recon {VERSION}")

def cmd_accounts(args):
    accounts = get_accounts()
    if (not accounts): print(f"{Fore.YELLOW}(I) No accounts are linked.")
    else:
        print(f"(I) Linked accounts ({len(accounts)}):")
        for i, acc in enumerate(accounts): 
            print(f"  {i+1}. {acc['displayName']} ({acc['emailAddress']})")

def cmd_remove_account(args):
    founded = find_accounts(args.account)
    
    if (not founded): raise SystemExit(f"{Fore.RED}(!) Account not found.")

    if (not args.y):
        if (not confirm(f"{Fore.YELLOW}(?) Do you really want to delete {Style.BRIGHT}{args.account}{Style.NORMAL} account?{Fore.RESET} (You can re-link anytime.) (y/n): ")): 
            return 0

    try: removed = remove_account(founded[0]['permissionId'])
    except Exception as exc: raise SystemError(exc)

    if (not removed): raise SystemExit(f"{Fore.RED}(!) Account not found in tokens.")
    print("(I) Account deleted succesfull.")

    if (not confirm(f"{Fore.YELLOW}(?) Do you also want to delete {Style.BRIGHT}{args.account}'s storage{Style.NORMAL}? {Fore.RED}({Style.BRIGHT}Irreversible{Style.NORMAL} action.){Fore.RESET} (y/n): ")):
        return 0

    try:
        shutil.rmtree(Path(f"{STORAGE_PATH}/{founded[0]['permissionId']}"))
    except Exception as exc:
        raise SystemExit(f"{Fore.RED}(!) An error occurred while attempting to delete the storage ({exc}){Fore.RESET}; however, the account was successfully deleted.")

    print("(I) Account storage deleted succesfull.")

def cmd_conf_get(args):
    try:
        print(get_config(args.param))
    except KeyError:
        raise SystemExit(f"{Fore.RED}(!) Param don't exists.")

def cmd_conf_set(args):
    keys = args.param.split(".")
    leaf = keys[-1]
    bool_arg = leaf in BOOL_VALUES

    if (bool_arg): args.value = parse_bool(args.value)
    
    try:
        if (bool_arg): set_config(args.param, bool(args.value))
        else: set_config(args.param, args.value)
    except KeyError:
        raise SystemExit(f"{Fore.RED}(!) Param don't exists")
    
    print(f"(I) {args.param} -> {args.value}")

def cmd_snap(args):
    if (args.time): 
        query = f"{args.date}T{args.time}"
    else:
        query = args.date

    try: snap.snap(args.account, query, args.tracked)
    except Exception as exc: print(exc)

def build_parser() -> argparse.ArgumentParser:
    # ARGPARSE
    parser = argparse.ArgumentParser(prog="recon")
    parser.add_argument("-v", "--version", action="version", version=f"%(prog)s {VERSION}")
    sub = parser.add_subparsers(dest="command", metavar="<command>")

    #* - recon scan ------------------------------------------------------------
    c_scan = sub.add_parser("scan", help="sync and download changes from Drive")
    c_scan.add_argument("account", default="", nargs="?", metavar="account")
    c_scan.add_argument("-y", action="store_true", help="skip confirm to write a new version.")
    c_scan.set_defaults(func=cmd_scan)
    #* -------------------------------------------------------------------------

    #* - recon snap ------------------------------------------------------------
    c_snap = sub.add_parser("snap", help="reconstruct your file tree at a specific datetime")
    c_snap.add_argument("account", metavar="account", help="account to snap")
    c_snap.add_argument("date", metavar="date", help="date to be reconstructed (YYYY-MM-DD)")
    c_snap.add_argument("time", default="", nargs="?", metavar="time", help="extra, date and time to be reconstructed (HH:MM)")
    c_snap.add_argument("-t", "--tracked", action="store_true", help="use Recon detection time (trackedAt) instead of Drive modification time (default)")
    c_snap.set_defaults(func=cmd_snap)
    #* -------------------------------------------------------------------------

    #* - recon accounts --------------------------------------------------------
    c_acc = sub.add_parser("accounts", help="manage accounts")
    c_acc.set_defaults(func=cmd_accounts) # default: list
    c_acc_sub = c_acc.add_subparsers(metavar="<command> <account>")

        # recon accounts list <account_id>
    acc_list = c_acc_sub.add_parser("list", help="list linked accounts")
    acc_list.set_defaults(func=cmd_accounts)

        # recon accounts add
    acc_add = c_acc_sub.add_parser("add", help="link new account", aliases=["link", "new"])
    acc_add.set_defaults(func=cmd_add_account)

        # recon accounts remove <account_id>
    acc_remove = c_acc_sub.add_parser("remove", help="remove an account", aliases=["delete", "del", "erase"])
    acc_remove.add_argument("account", metavar="account", help="account id to remove")
    acc_remove.add_argument("-y", action="store_true", help="skip confirm")
    acc_remove.set_defaults(func=cmd_remove_account)
    #* -------------------------------------------------------------------------

    #* - recon config ----------------------------------------------------------
    c_conf = sub.add_parser("config", help="set/get configs")
    c_conf_sub = c_conf.add_subparsers(metavar="<get/set> <param>")

        # recon config get <arg>
    conf_get = c_conf_sub.add_parser("get", help="get an argument's value")
    conf_get.add_argument("param", metavar="<param>", help="param to get")
    conf_get.set_defaults(func=cmd_conf_get)
    
        # recon config set <arg>
    conf_set = c_conf_sub.add_parser("set", help="set an argument's value")
    conf_set.add_argument("param", metavar="<param>", help="param to set")
    conf_set.add_argument("value", metavar="<param>", help="new value")
    conf_set.set_defaults(func=cmd_conf_set)
    #* -------------------------------------------------------------------------

    #* - recon help ------------------------------------------------------------
    c_help = sub.add_parser("help", help="show this help message and exit")
    c_help.set_defaults(func=lambda args: (parser.print_help(), 0)[1])
    #* -------------------------------------------------------------------------

    #* - recon version ---------------------------------------------------------
    c_help = sub.add_parser("version", help="show program's version number and exit")
    c_help.set_defaults(func=cmd_version)
    #* -------------------------------------------------------------------------

    return parser

def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)

    if not hasattr(args, "func"):
        parser.print_help()
        return 0

    return args.func(args)

if __name__ == "__main__":
    raise SystemExit(main())