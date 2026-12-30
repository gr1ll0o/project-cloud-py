"""Autenticación OAuth 2.0 con Google."""
from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlparse
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow
from googleapiclient.discovery import build
from config import CREDENTIALS_PATH, TOKEN_PATH, SCOPES, FIRST_TIME
from color import Fore, Style
import json
import threading
import webbrowser
import os

os.environ.setdefault("OAUTHLIB_INSECURE_TRANSPORT", "1")

if not CREDENTIALS_PATH.is_file():
    raise FileNotFoundError(f"{Fore.RED}(!) The credentials file was not found.: {CREDENTIALS_PATH}")

with CREDENTIALS_PATH.open(encoding="utf-8") as key_file: _client_config = json.load(key_file)
KEYS: dict[str, Any] = _client_config.get("installed") or _client_config

def remove_account(permission_id: str) -> bool:
    """Elimina la cuenta con ese permissionId de tokens.json."""
    entries = _read_token_entries()
    kept = [
        entry for entry in entries
        if entry.get("user", {}).get("permissionId") != permission_id
    ]

    if len(kept) == len(entries):
        return False

    _write_token_entries(kept)
    return True

def _credentials_from_token_info(info: dict[str, Any]) -> Credentials:
    """Crea credenciales a partir de un ``token.json``."""

    if "token" in info and "access_token" not in info: return Credentials.from_authorized_user_info(info, SCOPES)

    expiry = None
    expiry_date = info.get("expiry_date")
    if expiry_date: expiry = datetime.fromtimestamp(expiry_date / 1000, tz=timezone.utc).replace(tzinfo=None)

    raw_scope = info.get("scope")

    if isinstance(raw_scope, str): scopes = raw_scope.split()
    elif isinstance(raw_scope, (list, tuple)): scopes = list(raw_scope)
    else: scopes = []

    return Credentials(
        token=info.get("access_token"),
        refresh_token=info.get("refresh_token"),
        token_uri=KEYS.get("token_uri", "https://oauth2.googleapis.com/token"),
        client_id=KEYS["client_id"],
        client_secret=KEYS["client_secret"],
        scopes=scopes or SCOPES,
        expiry=expiry,
    )

USER_FIELDS = ("displayName", "emailAddress", "permissionId")

@dataclass
class Account:
    credentials: Credentials
    user: dict[str, Any]

def _normalize_user(user: dict[str, Any]) -> dict[str, Any]:
    return {field: user.get(field, "") for field in USER_FIELDS}

def _fetch_user(credentials: Credentials) -> dict[str, Any]:
    drive = build("drive", "v3", credentials=credentials)
    fields = "user(displayName,emailAddress,permissionId)"
    user = drive.about().get(fields=fields).execute()["user"]
    
    return _normalize_user(user)

def _token_info_from_credentials(credentials: Credentials, user: dict[str, Any] | None = None) -> dict[str, Any]:
    """Serializa las credenciales conservando el formato de ``token.json``."""

    info: dict[str, Any] = {
        "access_token": credentials.token,
        "refresh_token": credentials.refresh_token,
        "scope": " ".join(credentials.scopes or SCOPES),
        "expiry_date": None,
    }

    if credentials.expiry:
        expiry = credentials.expiry
        if expiry.tzinfo is None: expiry = expiry.replace(tzinfo=timezone.utc)
        info["expiry_date"] = int(expiry.timestamp() * 1000)

    info = {key: value for key, value in info.items() if value is not None}
    if user is not None: info["user"] = _normalize_user(user)

    return info

def _read_token_entries() -> list[dict[str, Any]]:
    if not TOKEN_PATH.exists(): return []
    loaded = json.loads(TOKEN_PATH.read_text(encoding="utf-8"))

    return loaded if isinstance(loaded, list) else [loaded]

def _write_token_entries(entries: list[dict[str, Any]]) -> None:
    temp_path = TOKEN_PATH.with_suffix(".tmp")
    try:
        with temp_path.open("w", encoding="utf-8") as file:
            json.dump(entries, file, indent=2, ensure_ascii=False)
            file.write("\n")
            file.flush()
            os.fsync(file.fileno())
        os.replace(temp_path, TOKEN_PATH)
        TOKEN_PATH.chmod(0o600)
    finally:
        if temp_path.exists(): temp_path.unlink()

def save_tokens(credentials: Credentials, user: dict[str, Any] | None = None) -> None:
    entries = _read_token_entries()
    new_entry = _token_info_from_credentials(credentials, user)

    for i, entry in enumerate(entries):
        if entry.get("refresh_token") == new_entry.get("refresh_token"):
            # if no new user is provided, keep the one that was already saved.
            if user is None and "user" in entry: new_entry["user"] = entry["user"]
            entries[i] = new_entry
            break
    else: entries.append(new_entry)

    _write_token_entries(entries)

def _resolve_account(entry: dict[str, Any]) -> Account:
    credentials = _credentials_from_token_info(entry)
    refreshed = False

    if not credentials.valid:
        if credentials.expired and credentials.refresh_token:
            credentials.refresh(Request())
            refreshed = True
        else:
            raise ValueError("(!) The saved credentials are not valid and cannot be refreshed.")

    user = entry.get("user")
    if not user:
        user = _fetch_user(credentials)
        refreshed = True  # force a save with the new metadata

    if refreshed: save_tokens(credentials, user)

    return Account(credentials=credentials, user=_normalize_user(user))


def load_accounts() -> list[Account]:
    """load tokens, refresh if necessary, and fill in ``user`` if it is missing."""
    accounts: list[Account] = []

    for entry in _read_token_entries():
        try: accounts.append(_resolve_account(entry))
        except Exception as exc: print("The tokens could not be reused.", exc)

    return accounts


def get_accounts() -> list[dict[str, Any]]:
    """Returns ONLY the user data stored in ``tokens.json``."""
    users: list[dict[str, Any]] = []

    for entry in _read_token_entries():
        user = entry.get("user")
        if user: users.append(_normalize_user(user)); continue

        # old tokens without metadata: resolve once and save cache
        try:  users.append(_resolve_account(entry).user)
        except Exception as exc: print("The tokens could not be reused.", exc)

    return users

class _AuthHTTPServer(ThreadingHTTPServer):
    """Servidor local que espera la redirección de Google."""
    daemon_threads = True
    flow: Flow
    result: dict[str, Any]
    done: threading.Event

class _AuthRequestHandler(BaseHTTPRequestHandler):
    server: _AuthHTTPServer

    def do_GET(self) -> None:
        parsed = urlparse(self.path)

        if parsed.path != "/":
            self._respond(404, "Not found")
            return

        params = parse_qs(parsed.query)

        error = params.get("error", [None])[0]
        if error:
            self._respond(400, "Auth cancelled.")
            self.server.result["error"] = error
            self.server.done.set()
            return

        code = params.get("code", [None])[0]
        if not code:
            self._respond(400, "Missing auth code.")
            return

        try:
            self.server.flow.fetch_token(code=code)
        except Exception as exc:
            self._respond(500, "Auth error.")
            self.server.result["error"] = exc
        else:
            self._respond(
                200,
                """<!doctype html>
                <html>
                  <body>
                    <h1>Succesfull auth!!!</h1>
                    <p>Podés cerrar esta pestaña.</p>
                    <script>window.close();</script> <!-- it seems that doesn't works -->
                  </body>
                </html>""",
                content_type="text/html; charset=utf-8",
            )
            self.server.result["credentials"] = self.server.flow.credentials
        finally:
            self.server.done.set()

    def _respond(
        self,
        status: int,
        body: str,
        content_type: str = "text/plain; charset=utf-8",
    ) -> None:
        payload = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, format: str, *args: Any) -> None:
        """Silencia el log por defecto de ``http.server``."""

def start_google_authentication() -> Credentials:
    """Inicia el flujo OAuth y devuelve las credenciales obtenidas."""
    server = _AuthHTTPServer(("127.0.0.1", 0), _AuthRequestHandler)
    server_thread: threading.Thread | None = None

    try:
        port = server.server_address[1]
        redirect_url = f"http://127.0.0.1:{port}"

        flow = Flow.from_client_config({"installed": KEYS}, scopes=SCOPES, redirect_uri=redirect_url)
        auth_url, _ = flow.authorization_url(access_type="offline", prompt="consent")

        server.flow = flow
        server.result = {}
        server.done = threading.Event()

        server_thread = threading.Thread(target=server.serve_forever, name="google-oauth-server", daemon=True)
        server_thread.start()

        if not webbrowser.open(auth_url):
            print("(I) Abrí esta URL en tu navegador:")
            print(auth_url)

        while not server.done.wait(0.5): pass

        error = server.result.get("error")
        if error is not None:
            if isinstance(error, Exception): raise error
            raise RuntimeError(error)

        credentials = server.result.get("credentials")
        if credentials is None: raise RuntimeError("Google no devolvió credenciales.")

        return credentials
    finally:
        if server_thread is not None:
            server.shutdown()
            server_thread.join(timeout=2)
        server.server_close()
        print("Local server closed.")

def get_authenticated_client(already_selected_account: Any | None = None) -> Credentials:
    """Recupera la sesión existente o inicia una nueva."""

    new = already_selected_account in ("new", "init") # flag to add new account from args

    if already_selected_account and not new and not TOKEN_PATH.exists():
        raise SystemExit(f"{Fore.RED}(!) Account not found or file not exists.")

    accounts = load_accounts()

    if already_selected_account and not new:
        print(f"(?) Searching account...")
        for account in accounts:
            if already_selected_account == account.user["permissionId"]:
                print(f"{Fore.GREEN}(?) Account found. Loading...")
                return account.credentials
        raise SystemExit(f"{Fore.RED}(!) Account not found.")

    if accounts and not new:
        print("(I) Choose an account:")
        for n, account in enumerate(accounts, 1):
            print(f"  {n}. {Style.BRIGHT}{account.user['displayName']}{Style.NORMAL} ({account.user['emailAddress']})")
        other = len(accounts)+1
        print(f"  {other}. Use other account.\n")

        while True:
            raw = input("Account#> ").strip()
            if raw.isdigit():
                choice = int(raw)
                if 1 <= choice <= len(accounts): return accounts[choice - 1].credentials
                if (choice == other): break
            raise SystemExit(f"{Fore.RED}(!) Invalid option. Try again.")

    if not accounts and not new and not FIRST_TIME: print(Fore.YELLOW + "(!) You don't have any linked accounts.")
    if new: print(f"{Fore.BLUE}(I) Adding a new account.")
    print("(I) Log your account in the browser.")
    print("(?) Waiting for credentials...")

    try:
        credentials = start_google_authentication()
        user = _fetch_user(credentials)
    except Exception as e:
        raise SystemExit(f"{Fore.RED}(!) Error al obtener credenciales: {e}")

    if not credentials.refresh_token:
        print(f"{Fore.YELLOW}(!) Google no devolvió refresh_token: esta sesión no se va a renovar automáticamente.")

    for account in accounts:
        if user["permissionId"] == account.user["permissionId"]:
            print(f"{Fore.YELLOW}(!) Account already exists. Using saved session...")
            return account.credentials

    save_tokens(credentials, user)
    print("(I) Tokens saved.")

    return credentials