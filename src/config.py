import json
from pathlib import Path
from zoneinfo import ZoneInfo
from color import Fore, Style

# carpeta raíz del proyecto
BASE_DIR = Path(__file__).resolve().parent.parent

# settings.json
CONFIG_PATH = BASE_DIR / "settings.json"
DEFAULT_CONFIG: dict = { # to settings generations
    "paths": {"credentials": "credentials.json","token": "tokens.json","recon": "recon",},
    "google_drive": {"scopes": ["https://www.googleapis.com/auth/drive.readonly"],"page_size": 1000,},
    "history": {"timezone": "America/Argentina/Buenos_Aires",},
}

def write_default_config() -> None:
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH.write_text(json.dumps(DEFAULT_CONFIG, indent=4, ensure_ascii=False) + "\n",encoding="utf-8")

def load_config() -> dict:
    if not CONFIG_PATH.is_file():
        print(f"(!) Configuration file not found: {CONFIG_PATH}")
        print(f"(I) Creating default configuration at {CONFIG_PATH}")
        write_default_config()

    with CONFIG_PATH.open(encoding="utf-8") as file: return json.load(file)

CONFIG = load_config()

def resolve_path(key: str) -> Path:
    """Convierte paths relativas a absolutas"""
    value = CONFIG["paths"][key]
    path = Path(value)
    if not path.is_absolute(): path = BASE_DIR / path
    return path

CREDENTIALS_PATH = resolve_path("credentials") # app de Google
TOKEN_PATH = resolve_path("token") # sesión de la cuenta
RECON_HOME_PATH = resolve_path("recon") # raíz de datos

SCOPES = CONFIG["google_drive"]["scopes"]
PAGE_SIZE = CONFIG["google_drive"]["page_size"]
_raw = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))

LOCAL_TZ = ZoneInfo(_raw["history"]["timezone"])