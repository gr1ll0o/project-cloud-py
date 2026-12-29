"""Recon: exploración recursiva del árbol de Google Drive.
"""
from collections import deque
from pathlib import Path
from typing import Any
from config import RECON_HOME_PATH, PAGE_SIZE
from color import Fore, Style
from time import sleep

# devuelve los directorios segun cuenta (permissionId)
def account_dirs(permission_id: str) -> list[Path]: 
    return [
        RECON_HOME_PATH / permission_id / "files", 
        RECON_HOME_PATH / permission_id / "history"
    ]

# devuelve el directorio del historial segun cuenta
def history_dir(permission_id: str) -> Path: 
    return RECON_HOME_PATH / permission_id / "history"

def setup(permission_id: str) -> bool:
    """Crea el arbol de directorios local de Recon"""
    try:
        for directory in [RECON_HOME_PATH, *account_dirs(permission_id)]: 
            directory.mkdir(parents=True, exist_ok=True)
        return True
    except OSError as exc:
        print(f"(!) Recon setup failed: {exc}")
        return False


def scan(drive: Any, page_size: int = PAGE_SIZE) -> dict[str, list[dict[str, Any]]]:
    """Recorre Drive desde la raíz y separa carpetas de archivos.

    Devuelve ``{"dirs": [...], "files": [...]}``. Cada elemento incluye los
    campos pedidos a la API más ``path``, la ruta relativa dentro de Drive.
    """

    dirs: list[dict[str, Any]] = []
    files: list[dict[str, Any]] = []
    pending_dirs: deque[dict[str, str]] = deque([{"id": "root", "name": "", "path": ""}])
    seen_dirs: set[str] = {"root"}

    print("(I) Starting Recon...")

    visited = 0
    while pending_dirs:
        current_dir = pending_dirs.popleft()
        page_token: str | None = None
        visited += 1
        #if visited == 1 or visited % 10 == 0:
        print(f"\r\033[K{Fore.YELLOW}(I) Scanning folders: {visited} visited, {len(pending_dirs)} pending, {len(files)} files -> {current_dir['path'] or '/'}", end="", flush=True)

        while True:
            params: dict[str, Any] = {
                "q": f"'{current_dir['id']}' in parents and trashed = false",
                "pageSize": page_size,
                "orderBy": "folder,name",
                "fields": (
                    "nextPageToken, files(id, name, mimeType, size, "
                    "modifiedTime, parents, shortcutDetails(targetId, targetMimeType))"
                )
            }

            if page_token: params["pageToken"] = page_token

            response = drive.files().list(**params).execute()
            items = response.get("files", [])

            for item in items:
                item_path = (
                    f"{current_dir['path']}/{item['name']}"
                    if current_dir["path"]
                    else item["name"]
                )
                entry = {**item, "path": item_path, "del": False}

                mime_type = item.get("mimeType")
                shortcut = item.get("shortcutDetails", {})
                is_folder = mime_type == "application/vnd.google-apps.folder"
                is_folder_shortcut = (
                    mime_type == "application/vnd.google-apps.shortcut"
                    and shortcut.get("targetMimeType") == "application/vnd.google-apps.folder"
                )

                if is_folder or is_folder_shortcut:
                    folder_id = shortcut.get("targetId") if is_folder_shortcut else item["id"]
                    if not folder_id or folder_id in seen_dirs: continue
                    seen_dirs.add(folder_id)
                    dirs.append(entry)
                    pending_dirs.append({"id": folder_id, "name": item["name"], "path": item_path})
                else:
                    files.append(entry)

            page_token = response.get("nextPageToken")
            if not page_token: break
    print(f"\r\033[K(I) Scanning folders: {visited} visited, {len(pending_dirs)} pending, {len(files)} files -> {Fore.GREEN}DONE.", end="", flush=True)
    sleep(1)

    print()
    print(f"{Fore.GREEN}(I) Recon done.\n")
    return {"dirs": dirs, "files": files}