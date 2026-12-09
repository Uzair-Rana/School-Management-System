"""Encryption for the exam-paper vault (blueprint 7.3).

Each agency gets its own key, derived from VAULT_MASTER_KEY (or SECRET_KEY when unset) and the agency's
schema name, so a copied file from one agency cannot be read with another agency's key. Files are stored
encrypted under MEDIA_ROOT/<schema>/papers/ and are never served directly (see core.files).
In production, swap the master key for a KMS-held key.
"""
import base64
import os
import uuid

from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from django.conf import settings
from django.db import connection


def _fernet(schema=None):
    schema = schema or connection.schema_name
    master = (settings.VAULT_MASTER_KEY or settings.SECRET_KEY).encode()
    key = HKDF(algorithm=hashes.SHA256(), length=32, salt=b"school-erp-paper-vault",
               info=f"paper-vault:{schema}".encode()).derive(master)
    return Fernet(base64.urlsafe_b64encode(key))


def encrypt_text(text):
    return _fernet().encrypt((text or "").encode()).decode() if text else ""


def decrypt_text(token):
    return _fernet().decrypt(token.encode()).decode() if token else ""


def store(data: bytes):
    """Encrypt and save; returns the storage key (relative path)."""
    rel = f"{connection.schema_name}/papers/{uuid.uuid4().hex}.enc"
    full = os.path.join(settings.MEDIA_ROOT, rel)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, "wb") as fh:
        fh.write(_fernet().encrypt(data))
    return rel


def load(rel) -> bytes:
    if not rel.startswith(connection.schema_name + "/papers/") or ".." in rel:
        raise PermissionError("Not this agency's paper.")
    with open(os.path.join(settings.MEDIA_ROOT, rel), "rb") as fh:
        return _fernet().decrypt(fh.read())


def remove(rel):
    try:
        os.remove(os.path.join(settings.MEDIA_ROOT, rel))
    except (FileNotFoundError, TypeError):
        pass
