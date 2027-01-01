from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo
from color import Fore, Style
import json
import os
import sys

VERSION = "v0.3"

# project root folder
if getattr(sys, "frozen", False):
    BASE_DIR = Path(sys.executable).resolve().parent
else:
    BASE_DIR = Path(__file__).resolve().parent.parent

# settings.json
CONFIG_PATH = BASE_DIR / "settings.json"
BOOL_VALUES = ["first_time", "docs_to_pdf"]
DEFAULT_CONFIG: dict = { # to settings generations
    "paths": {
        "credentials": "credentials.json",
        "token": "tokens.json",
        ".storage": ".storage",
    },
    "google_drive": {
        "scopes": [
            "https://www.googleapis.com/auth/drive.readonly",
        ],
        "page_size": 1000,
    },
    "history": {
        "timezone": "America/Argentina/Buenos_Aires",
    },
    "general": {
        "first_time": True,
        "docs_to_pdf": False,
    }
}

def write_default_config() -> None:
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH.write_text(json.dumps(DEFAULT_CONFIG, indent=4, ensure_ascii=False) + "\n",encoding="utf-8")
    print(f"{Fore.GREEN}(I) Done.")

def load_config() -> dict:
    if not CONFIG_PATH.is_file():
        print(f"{Fore.YELLOW}(!) Configuration file not found: {CONFIG_PATH}")
        print(f"(I) Creating default configuration at {CONFIG_PATH}...")
        write_default_config()

    with CONFIG_PATH.open(encoding="utf-8") as file: return json.load(file)

def set_config(field: str, value: Any) -> Any:
    # general.first_time, google_drive.page_size, ...
    config = load_config()
    keys = field.split(".")
    target: Any = config

    for key in keys[:-1]:
        if not isinstance(target, dict) or key not in target: raise KeyError(f"Configuration field not found: {field}")
        target = target[key]

    leaf = keys[-1]
    if not isinstance(target, dict) or leaf not in target: raise KeyError(f"Configuration field not found: {field}")
    
    target[leaf] = value

    temp_path = CONFIG_PATH.with_suffix(".tmp")
    try:
        with temp_path.open("w", encoding="utf-8") as file:
            json.dump(config, file, indent=4, ensure_ascii=False)
            file.write("\n")
            file.flush()
            os.fsync(file.fileno())
        os.replace(temp_path, CONFIG_PATH)
    finally:
        if temp_path.exists(): temp_path.unlink()

    CONFIG.clear()
    CONFIG.update(config)
    return value

def get_config(field: str) -> Any:
    # general.first_time, google_drive.page_size, ...
    config = load_config()
    keys = field.split(".")
    target: Any = config

    for key in keys[:-1]:
        if not isinstance(target, dict) or key not in target:
            raise KeyError(f"Configuration field not found: {field}")
        target = target[key]

    leaf = keys[-1]
    if not isinstance(target, dict) or leaf not in target:
        raise KeyError(f"Configuration field not found: {field}")

    return target[leaf]

def resolve_path(key: str) -> Path:
    """Convierte paths relativas a absolutas"""
    value = CONFIG["paths"][key]
    path = Path(value)
    if not path.is_absolute(): path = BASE_DIR / path
    return path

# BASE
CONFIG = load_config()

# VARIABLES
CREDENTIALS_PATH = resolve_path("credentials") # app de Google
TOKEN_PATH = resolve_path("token") # sesión de la cuenta
STORAGE_PATH = resolve_path(".storage") # raíz de datos

SCOPES = CONFIG["google_drive"]["scopes"]
PAGE_SIZE = CONFIG["google_drive"]["page_size"]
_raw = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))

LOCAL_TZ = ZoneInfo(_raw["history"]["timezone"])
FIRST_TIME = CONFIG["general"]["first_time"]