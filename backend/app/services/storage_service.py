"""Document storage service with local filesystem implementation and S3 abstraction."""

import hashlib
import os
import re
import shutil
import uuid
from abc import ABC, abstractmethod
from pathlib import Path
from typing import BinaryIO, Optional, Tuple
from fastapi import UploadFile
from backend.app.core.config import settings
from backend.app.core.logging import logger


def sanitize_filename(filename: str) -> str:
    """Sanitize uploaded filename to avoid path traversal and invalid characters."""
    filename = os.path.basename(filename)
    filename = re.sub(r"[^\w\s\.-]", "_", filename).strip()
    return filename or "document"


class StorageProvider(ABC):
    @abstractmethod
    def save_file(self, file_obj: BinaryIO, filename: str) -> Tuple[str, str, int]:
        """Save file stream. Returns (stored_relative_or_full_path, sha256_checksum, byte_size)."""
        pass

    @abstractmethod
    def get_file_path(self, storage_key: str) -> Path:
        """Return accessible Path for the stored document."""
        pass

    @abstractmethod
    def delete_file(self, storage_key: str) -> bool:
        """Delete file from storage."""
        pass


class LocalStorageProvider(StorageProvider):
    def __init__(self, base_dir: Optional[str] = None):
        self.base_dir = Path(base_dir or settings.STORAGE_DIR).resolve()
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def save_file(self, file_obj: BinaryIO, filename: str) -> Tuple[str, str, int]:
        clean_name = sanitize_filename(filename)
        unique_prefix = uuid.uuid4().hex[:12]
        stored_filename = f"{unique_prefix}_{clean_name}"
        destination = (self.base_dir / stored_filename).resolve()

        sha256 = hashlib.sha256()
        total_size = 0

        # Reset cursor
        file_obj.seek(0)
        with open(destination, "wb") as f_out:
            while chunk := file_obj.read(1024 * 64):
                sha256.update(chunk)
                total_size += len(chunk)
                f_out.write(chunk)

        checksum = sha256.hexdigest()
        logger.info(f"Stored file '{filename}' at '{destination}' ({total_size} bytes, sha256={checksum[:10]}...)")
        return str(destination), checksum, total_size

    def get_file_path(self, storage_key: str) -> Path:
        path = Path(storage_key).resolve()
        # Verify path remains within allowed storage dir for security
        if not str(path).startswith(str(self.base_dir)):
            raise ValueError("Access denied: File path outside storage root.")
        if not path.exists():
            raise FileNotFoundError(f"File not found: {storage_key}")
        return path

    def delete_file(self, storage_key: str) -> bool:
        try:
            path = Path(storage_key).resolve()
            if path.exists() and str(path).startswith(str(self.base_dir)):
                os.remove(path)
                logger.info(f"Deleted storage file: {storage_key}")
                return True
        except Exception as e:
            logger.error(f"Failed to delete storage file {storage_key}: {e}")
        return False


storage_service = LocalStorageProvider()
