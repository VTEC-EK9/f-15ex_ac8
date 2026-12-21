"""Resolve weapon/container assets from decoded WT config without losing stores."""
import json
import subprocess
from pathlib import Path, PurePosixPath
LoadoutError = ValueError


def many(value):
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


class Definitions:
    def __init__(self, root, archive=None, extractor=None):
        self.root = Path(root).resolve()
        self.archive = Path(archive).resolve(strict=True) if archive else None
        self.extractor = Path(extractor).resolve(strict=True) if extractor else None
        self.cache = {}

    def read(self, value):
        # The source is case-insensitive. Reject traversal even on Windows.
        value = value.replace('\\', '/')
        relative = PurePosixPath(value)
        if relative.is_absolute() or ':' in value or '..' in relative.parts:
            raise LoadoutError('Invalid WT definition path: ' + value)
        path = (self.root / value.lower()).resolve()
        if not path.is_relative_to(self.root):
            raise LoadoutError('Definition escaped the decoded source root')
        if not path.exists() and self.archive and self.extractor:
            self.root.parent.mkdir(parents=True, exist_ok=True)
            subprocess.run([str(self.extractor), 'unpack_vromf', '-i', str(self.archive),
                '-o', str(self.root.parent), '--format', 'Json', '--no_dump_nm',
                '--folder', value.lower()], check=True, capture_output=True, timeout=60)
        if not path.is_file():
            raise LoadoutError('Missing WT definition: ' + value)
        if value.lower() not in self.cache:
            self.cache[value.lower()] = json.loads(path.read_text(encoding='utf-8-sig'))
        return self.cache[value.lower()]
