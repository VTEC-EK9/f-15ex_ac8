"""Resolved application and installer-managed dependency locations."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / 'runtime'


def dependency(name, *, required=True):
    defaults = {
        'extractor': RUNTIME / 'extractor/wt_ext_cli.exe',
        'node': RUNTIME / 'node/node.exe',
        'parser': RUNTIME / 'dagor/src/dae',
        'oodle': RUNTIME / 'oo2core_9_win64.dll',
        'blender': RUNTIME / 'blender/blender.exe',
        'sampler': ROOT / 'native/sample_acl.exe',
    }
    config = RUNTIME / 'settings.json'
    if config.is_file():
        defaults.update({key: Path(value) for key, value in json.loads(config.read_text(encoding='utf-8-sig')).items()})
    path = defaults[name].resolve()
    if required and not path.exists():
        raise FileNotFoundError(f'Missing {name}. Run Install.ps1 or repair its dependency paths.')
    return path
