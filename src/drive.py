"""Acceso a la API de Google Drive."""
from __future__ import annotations
from pathlib import Path
from googleapiclient.discovery import Resource, build
from googleapiclient.http import MediaIoBaseDownload
from auth import get_authenticated_client
from color import Fore, Style
from typing import Any
from config import get_config
import os

def get_drive(already_selected_account: Any | None = None) -> Resource:
    """Devuelve un cliente autenticado de Google Drive (API v3)."""
    credentials = get_authenticated_client(already_selected_account)
    return build("drive", "v3", credentials=credentials)

DOCS_TO_PDF = ("application/vnd.openxmlformats-officedocument.wordprocessingml.document", ".docx")
if (get_config("general.docs_to_pdf")):
    DOCS_TO_PDF = ("application/pdf", ".pdf")

NATIVE_EXPORTS: dict[str, tuple[str, str]] = {
    "application/vnd.google-apps.document": DOCS_TO_PDF,
    "application/vnd.google-apps.spreadsheet": ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", ".xlsx"),
    "application/vnd.google-apps.presentation": ("application/vnd.openxmlformats-officedocument.presentationml.presentation", ".pptx"),
    "application/vnd.google-apps.drawing": ("image/png", ".png"),
}

def download_file(drive, file_id: str, mime_type: str, path: Path, temp_dir, count, total, before_replace=None) -> Path:
    """Descarga un archivo de Drive según su ``mimeType`` y devuelve la ruta final."""
    if mime_type == "application/vnd.google-apps.folder": raise ValueError(f"(X) A folder cannot be downloaded: {file_id}")
    if mime_type == "application/vnd.google-apps.shortcut":
        details = (
            drive.files().get(fileId=file_id, fields="shortcutDetails(targetId, targetMimeType)")
            .execute().get("shortcutDetails", {})
        )

        target_id = details.get("targetId")
        target_mime = details.get("targetMimeType")
        if not target_id or not target_mime: raise ValueError(f"(X) The shortcut {file_id} does not have a valid destination.")

        return download_file(drive, target_id, target_mime, path, temp_dir, count, total, before_replace)

    extension: str | None = None

    if mime_type in NATIVE_EXPORTS:
        export_mime_type, extension = NATIVE_EXPORTS[mime_type]
        request = drive.files().export_media(fileId=file_id, mimeType=export_mime_type)
    elif mime_type.startswith("application/vnd.google-apps."):
        raise ValueError(f"(X) Native Google type not supported for export: {mime_type}")
    else: request = drive.files().get_media(fileId=file_id)

    if extension: path = path.with_suffix(extension)

    if path.is_dir(): raise ValueError(f"El destino es un directorio, no un archivo: {path}")

    metadata = drive.files().get(fileId=file_id, fields="size, name").execute()
    expected_size = int(metadata["size"]) if "size" in metadata else None
    temp_path = Path(temp_dir) / f"{file_id}_{path.name}"
    temp_path.parent.mkdir(parents=True, exist_ok=True)

    try:
        with temp_path.open("wb") as fh:
            downloader = MediaIoBaseDownload(fh, request)
            done = False
            while not done:
                status, done = downloader.next_chunk()
                print(f"(I) ({status.resumable_progress}/{status.total_size}) Downloading {metadata["name"]}: {int(status.progress() * 100)}% ({count}/{total})")

            fh.flush()
            os.fsync(fh.fileno())

        actual_size = temp_path.stat().st_size if temp_path.exists() else None
        if actual_size is None:
            raise RuntimeError(f"(X) The download of {path.name} failed or resulted in an empty file."  + Fore.WHITE)
        if expected_size is not None and mime_type not in NATIVE_EXPORTS and actual_size != expected_size:
            raise RuntimeError(f"(X) The download of {path.name} failed: expected {expected_size} bytes, got {actual_size}."  + Fore.WHITE)
        
        path.parent.mkdir(parents=True, exist_ok=True)
        if before_replace is not None: before_replace(path)
        os.replace(temp_path, path)
        print(Fore.GREEN + "(I) Download completed successfully." + Fore.WHITE)
    except BaseException:
        if temp_path.exists(): temp_path.unlink()
        raise

    return path
