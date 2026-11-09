"""Autenticación OAuth 2.0 con Google.
"""

from __future__ import annotations
import json
import os
import threading
import webbrowser
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow

# OAuthlib rechaza redirect_uri con http:// salvo que se habilite explícitamente.
# El servidor local de Google usa http://127.0.0.1, así que es seguro hacerlo.
os.environ.setdefault("OAUTHLIB_INSECURE_TRANSPORT", "1")

BASE_DIR = Path(__file__).resolve().parent.parent

SCOPES = ["https://www.googleapis.com/auth/drive.readonly"]


def _resolve_data_file(name: str) -> Path:
    """Busca ``name`` en el directorio actual y, si no existe, en la raíz.
    """

    cwd_path = Path.cwd() / name
    if cwd_path.exists():
        return cwd_path
    return BASE_DIR / name


KEY_PATH = _resolve_data_file("credentials.json")
TOKEN_PATH = _resolve_data_file("token.json")

if not KEY_PATH.exists(): raise FileNotFoundError(f"No se encontró: {KEY_PATH}")

with KEY_PATH.open(encoding="utf-8") as key_file: _client_config = json.load(key_file)

# Google entrega el bloque "installed" para clientes de escritorio.
KEYS: dict[str, Any] = _client_config.get("installed") or _client_config

def _credentials_from_token_info(info: dict[str, Any]) -> Credentials:
    """Crea credenciales a partir de un ``token.json``.
    """

    if "token" in info and "access_token" not in info: return Credentials.from_authorized_user_info(info, SCOPES)

    expiry = None
    expiry_date = info.get("expiry_date")
    if expiry_date:
        expiry = datetime.fromtimestamp(expiry_date / 1000, tz=timezone.utc).replace(tzinfo=None)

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


def _token_info_from_credentials(credentials: Credentials) -> dict[str, Any]:
    """Serializa las credenciales conservando el formato de ``token.json``."""

    info: dict[str, Any] = {
        "access_token": credentials.token,
        "refresh_token": credentials.refresh_token,
        "scope": " ".join(credentials.scopes or SCOPES),
        "token_type": "Bearer",
        "expiry_date": None,
    }

    if credentials.expiry:
        expiry = credentials.expiry
        if expiry.tzinfo is None: expiry = expiry.replace(tzinfo=timezone.utc)
        info["expiry_date"] = int(expiry.timestamp() * 1000)

    return {key: value for key, value in info.items() if value is not None}


def _save_tokens(credentials: Credentials) -> None:
    TOKEN_PATH.write_text(json.dumps(_token_info_from_credentials(credentials), indent=2), encoding="utf-8",)
    TOKEN_PATH.chmod(0o600)


class _AuthHTTPServer(ThreadingHTTPServer):
    """Servidor local que espera la redirección de Google."""

    daemon_threads = True
    flow: Flow
    result: dict[str, Any]
    done: threading.Event


class _AuthRequestHandler(BaseHTTPRequestHandler):
    server: _AuthHTTPServer

    def do_GET(self) -> None:  # noqa: N802 (nombre impuesto por BaseHTTPRequestHandler)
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
        except Exception as exc:  # noqa: BLE001 (se propaga al hilo principal)
            self._respond(500, "Auth error.")
            self.server.result["error"] = exc
        else:
            self._respond(
                200,
                "<h1>Succesfull auth</h1>",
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

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        """Silencia el log por defecto de ``http.server``."""


def start_google_authentication() -> Credentials:
    """Inicia el flujo OAuth y devuelve las credenciales obtenidas."""

    server = _AuthHTTPServer(("127.0.0.1", 0), _AuthRequestHandler)
    server_thread: threading.Thread | None = None

    try:
        port = server.server_address[1]
        redirect_url = f"http://127.0.0.1:{port}"

        flow = Flow.from_client_config(
            {"installed": KEYS},
            scopes=SCOPES,
            redirect_uri=redirect_url,
        )
        auth_url, _ = flow.authorization_url(
            access_type="offline",
            prompt="consent",
        )

        server.flow = flow
        server.result = {}
        server.done = threading.Event()

        server_thread = threading.Thread(
            target=server.serve_forever,
            name="google-oauth-server",
            daemon=True,
        )
        server_thread.start()

        if not webbrowser.open(auth_url):
            print("(I) Abrí esta URL en tu navegador:")
            print(auth_url)

        while not server.done.wait(0.5):
            pass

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


def get_authenticated_client() -> Credentials:
    """Recupera la sesión existente o inicia una nueva."""

    # 1. Intentamos reutilizar los tokens guardados.
    if TOKEN_PATH.exists():
        try:
            info = json.loads(TOKEN_PATH.read_text(encoding="utf-8"))
            credentials = _credentials_from_token_info(info)

            if not credentials.valid:
                if credentials.expired and credentials.refresh_token:
                    credentials.refresh(Request())
                    _save_tokens(credentials)
                else:
                    raise ValueError("Las credenciales guardadas no son válidas y no se pueden refrescar.")

            print("Recovered session.")
            return credentials
        except Exception as exc:  # noqa: BLE001
            print("The tokens could not be reused. An attempt will be made to authenticate again.", exc)

    # 2. Iniciamos el flujo de autenticación.
    credentials = start_google_authentication()

    # 3. Conservamos el refresh token anterior si no llega uno nuevo.
    if TOKEN_PATH.exists():
        try:
            previous = json.loads(TOKEN_PATH.read_text(encoding="utf-8"))
            if not credentials.refresh_token:
                credentials.refresh_token = previous.get("refresh_token")
        except (OSError, json.JSONDecodeError):
            # Si los tokens anteriores son ilegibles, usamos los nuevos.
            pass

    # 4. Guardamos los tokens.
    _save_tokens(credentials)

    print("Tokens saved.")
    return credentials
