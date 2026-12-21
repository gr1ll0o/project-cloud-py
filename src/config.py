import json
from pathlib import Path
from zoneinfo import ZoneInfo

BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_PATH = BASE_DIR / "settings.json"

def load_config() -> dict:
    if not CONFIG_PATH.is_file():
        raise FileNotFoundError(f"(!) Configuration file not found: {CONFIG_PATH}")

    with CONFIG_PATH.open(encoding="utf-8") as file:
        return json.load(file)

CONFIG = load_config()

def resolve_path(key: str) -> Path:
    value = CONFIG["paths"][key]
    path = Path(value)

    if not path.is_absolute(): path = BASE_DIR / path

    return path

CREDENTIALS_PATH = resolve_path("credentials")
TOKEN_PATH = resolve_path("token")
RECON_HOME_PATH = resolve_path("recon")
SCOPES = CONFIG["google_drive"]["scopes"]
PAGE_SIZE = CONFIG["google_drive"]["page_size"]
_raw = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))

LOCAL_TZ = ZoneInfo(_raw["history"]["timezone"])
