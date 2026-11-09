"""Acceso a la API de Google Drive.
"""
from __future__ import annotations
from googleapiclient.discovery import Resource, build
from auth import get_authenticated_client


def get_drive() -> Resource:
    """Devuelve un cliente autenticado de Google Drive (API v3)."""

    credentials = get_authenticated_client()
    return build("drive", "v3", credentials=credentials)