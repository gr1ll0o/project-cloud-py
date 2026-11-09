"""Recon: exploración recursiva del árbol de Google Drive.
"""
from collections import deque
from pathlib import Path
from typing import Any

RECON_HOME_PATH = Path("/home/grill0/Projects/project-cloud-py/recon")
RECON_DIRS = [RECON_HOME_PATH, RECON_HOME_PATH / "files", RECON_HOME_PATH / "history",]
FOLDER_MIME_TYPE = "application/vnd.google-apps.folder"

def setup() -> bool:
    """Crea el árbol de directorios local de Recon."""

    try:
        for directory in RECON_DIRS: directory.mkdir(parents=True, exist_ok=True)
        return True
    except OSError as exc:
        print(f"(!) Recon setup failed: {exc}")
        return False


def scan(drive: Any, page_size: int = 1000) -> dict[str, list[dict[str, Any]]]:
    """Recorre Drive desde la raíz y separa carpetas de archivos.

    Devuelve ``{"dirs": [...], "files": [...]}``. Cada elemento incluye los
    campos pedidos a la API más ``path``, la ruta relativa dentro de Drive.
    """

    dirs: list[dict[str, Any]] = []
    files: list[dict[str, Any]] = []

    pending_dirs: deque[dict[str, str]] = deque([{"id": "root", "name": "", "path": ""}])

    print("(I) Starting Recon...")

    while pending_dirs:
        current_dir = pending_dirs.popleft()
        page_token: str | None = None

        while True:
            params: dict[str, Any] = {
                "q": f"'{current_dir['id']}' in parents and trashed = false",
                "pageSize": page_size,
                "orderBy": "folder,name",
                "fields": (
                    "nextPageToken, files(id, name, mimeType, size, "
                    "modifiedTime, parents)"
                ),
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
                entry = {**item, "path": item_path}

                if item.get("mimeType") == FOLDER_MIME_TYPE:
                    dirs.append(entry)
                    pending_dirs.append(
                        {
                            "id": item["id"],
                            "name": item["name"],
                            "path": item_path,
                        }
                    )
                else:
                    files.append(entry)

            page_token = response.get("nextPageToken")
            if not page_token: break

    print("(I) Recon finished.")
    return {"dirs": dirs, "files": files}