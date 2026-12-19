"""Acceso a la API de Google Drive."""
from __future__ import annotations

from pathlib import Path

from googleapiclient.discovery import Resource, build
from googleapiclient.http import MediaIoBaseDownload

from auth import get_authenticated_client


def get_drive() -> Resource:
    """Devuelve un cliente autenticado de Google Drive (API v3)."""

    credentials = get_authenticated_client()
    return build("drive", "v3", credentials=credentials)


# MimeType nativo de Google -> (mimeType de exportación, extensión)
NATIVE_EXPORTS: dict[str, tuple[str, str]] = {
    "application/vnd.google-apps.document": (
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ".docx",
    ),
    "application/vnd.google-apps.spreadsheet": (
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        ".xlsx",
    ),
    "application/vnd.google-apps.presentation": (
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        ".pptx",
    ),
    "application/vnd.google-apps.drawing": ("image/png", ".png"),
}


def download_file(drive, file_id: str, mime_type: str, path: Path) -> Path:
    """Descarga un archivo de Drive según su ``mimeType`` y devuelve la ruta final."""

    if mime_type == "application/vnd.google-apps.folder":
        raise ValueError(f"No se puede descargar una carpeta: {file_id}")

    # Los atajos apuntan a otro archivo: resolvemos su destino y recursamos.
    if mime_type == "application/vnd.google-apps.shortcut":
        details = (
            drive.files()
            .get(
                fileId=file_id,
                fields="shortcutDetails(targetId, targetMimeType)",
            )
            .execute()
            .get("shortcutDetails", {})
        )

        target_id = details.get("targetId")
        target_mime = details.get("targetMimeType")
        if not target_id or not target_mime:
            raise ValueError(f"El atajo {file_id} no tiene un destino válido.")

        return download_file(drive, target_id, target_mime, path)

    extension: str | None = None

    if mime_type in NATIVE_EXPORTS:
        export_mime_type, extension = NATIVE_EXPORTS[mime_type]
        request = drive.files().export_media(
            fileId=file_id,
            mimeType=export_mime_type,
        )
    elif mime_type.startswith("application/vnd.google-apps."):
        raise ValueError(
            f"Tipo nativo de Google no soportado para exportar: {mime_type}"
        )
    else:
        request = drive.files().get_media(fileId=file_id)

    if extension:
        path = path.with_suffix(extension)

    path.parent.mkdir(parents=True, exist_ok=True)

    if path.is_dir():
        raise ValueError(f"El destino es un directorio, no un archivo: {path}")

    with open(path, "wb") as fh:
        downloader = MediaIoBaseDownload(fh, request)
        done = False
        while not done:
            status, done = downloader.next_chunk()
            print(f"(I) Descargando {path.name}: {int(status.progress() * 100)}%")

    return path
