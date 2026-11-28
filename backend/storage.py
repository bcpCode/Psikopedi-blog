"""Where processed images are kept.

Files live under MEDIA_ROOT as `<media id>/<name>-<variant>` (for example
`3f2a.../kutu-nefesi-960.webp`): the random id makes addresses unguessable
and collision-free, the name helps image search. Only the app writes here,
and only processed images.

One implementation today, the local disk (a Docker volume in compose). The
interface is small so an S3-compatible store can replace it when hosting is
decided (goal H10).
"""

import os
import re
import shutil
import tempfile
from pathlib import Path

# The only paths the site ever serves from storage.
SAFE_PATH = re.compile(r"^[0-9a-f]{32}/[a-z0-9-]{1,60}-(?:\d{1,5}|og)\.(?:webp|jpg|png)$")


class LocalStorage:
    def __init__(self, root: Path):
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        if not SAFE_PATH.match(key):
            raise ValueError(f"unsafe storage key: {key!r}")
        path = (self.root / key).resolve()
        if self.root not in path.parents:  # belt and braces: never leave the root
            raise ValueError(f"unsafe storage key: {key!r}")
        return path

    def save(self, key: str, data: bytes) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        # Write then rename, so a reader never sees half a file.
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".upload-")
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(data)
            os.replace(tmp, path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise

    def read(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def file_path(self, key: str) -> Path | None:
        """The file for `key`, or None if the key is unsafe or the file is missing."""
        try:
            path = self._path(key)
        except ValueError:
            return None
        return path if path.is_file() else None

    def delete_folder(self, folder: str) -> None:
        if not re.fullmatch(r"[0-9a-f]{32}", folder):
            raise ValueError(f"unsafe folder: {folder!r}")
        shutil.rmtree(self.root / folder, ignore_errors=True)
