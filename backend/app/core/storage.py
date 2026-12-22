"""Private object storage. Keys are generated locally, never derived from uploads."""
from pathlib import Path
import re
from uuid import uuid4


class Storage:
    def __init__(self, root: Path):
        self.root = root.resolve()

    def path(self, key: str) -> Path:
        if not re.fullmatch(r'(originals|images|thumbnails)/[0-9a-f]{32}\.(json|jpg|png)', key):
            raise ValueError('Invalid storage key')
        path = (self.root / key).resolve()
        if not path.is_relative_to(self.root):
            raise ValueError('Invalid storage location')
        return path

    def write(self, category: str, suffix: str, data: bytes, db) -> str:
        key = f'{category}/{uuid4().hex}.{suffix}'
        path = self.path(key)
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        # Exclusive generated names prevent overwriting earlier version objects.
        with path.open('xb') as output:
            db.info.setdefault('created_files', []).append(path)
            path.chmod(0o600)
            output.write(data)
        return key
