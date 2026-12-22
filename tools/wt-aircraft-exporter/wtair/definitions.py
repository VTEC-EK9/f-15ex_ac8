"""Resolve weapon/container assets from decoded WT config without losing stores."""
import json
import subprocess
from pathlib import Path, PurePosixPath
LoadoutError = ValueError


class MissingDefinition(ValueError):
    """The requested definition is absent from the decoded game data."""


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

    def unpack(self, value):
        self.root.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run([str(self.extractor), 'unpack_vromf', '-i', str(self.archive),
            '-o', str(self.root.parent), '--format', 'Json', '--no_dump_nm',
            '--folder', value], check=True, capture_output=True, timeout=60)

    def read_aircraft(self, unit):
        folder = 'gamedata/flightmodels'
        try:
            return self.read(f'{folder}/{unit}.blk')
        except MissingDefinition:
            # Some aircraft use a hyphen in the definition and an underscore in
            # the model ID. Match against the actual filenames and verify the ID.
            if self.archive and self.extractor:
                self.unpack(folder)
            matches = []
            for path in sorted((self.root/folder).glob('*.blk')):
                if path.stem.lower().replace('-', '_') == unit:
                    definition = self.read(f'{folder}/{path.name}')
                    if definition.get('model') == unit:
                        matches.append(definition)
            if len(matches) == 1:
                return matches[0]
            if matches:
                raise LoadoutError(f'Multiple WT flight model definitions match {unit}')
            raise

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
            self.unpack(value.lower())
        if not path.is_file():
            raise MissingDefinition('Missing WT definition: ' + value)
        if value.lower() not in self.cache:
            self.cache[value.lower()] = json.loads(path.read_text(encoding='utf-8-sig'))
        return self.cache[value.lower()]
