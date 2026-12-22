"""Console and desktop entry points for the standalone aircraft exporter."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys

from wtair import catalogue_update, preview, source_steps
from wtair.aircraft_catalog import prepare_profile
from wtair.runtime import ROOT, dependency
from wtair.oodle import OodleUnavailable, open_decoder
from wtair.wt_source import write_json

CATALOGUE = ROOT / 'catalogue'


def index():
    path = catalogue_update.active_catalogue(CATALOGUE)
    file = path / 'catalog.json'
    return path, json.loads(file.read_text()) if file.is_file() else None


def export_aircraft(args):
    active, available = index()
    if not available:
        raise ValueError('Refresh the War Thunder aircraft list first.')
    local = [Path(path).resolve() for path in args.local_source]
    result = prepare_profile(active, args.unit, local, lambda message: print(message, flush=True))
    profile, sha = source_steps.load_profile(result['path'])
    work = Path(args.work).resolve() if args.work else ROOT / 'imports' / args.unit
    previous = work / 'profile.json'
    if previous.is_file() and source_steps.load_profile(str(previous))[1] != sha:
        raise ValueError('Choose a fresh work folder for the new game build or aircraft.')
    options = argparse.Namespace(
        work=work, source_root=[active / 'source', *local],
        manifest=Path(available['manifest']), command='fetch',
    )
    source_steps.source_step(options, profile, sha)
    source_steps.export_step(options, profile, sha)
    previous.write_bytes(Path(result['path']).read_bytes())
    if not (work / 'blender-ready').is_dir():
        preview.prepare(work, profile, lambda message: print(message, flush=True))
    print(f'Finished. Open the OBJ files in {work / "blender-ready"}.', flush=True)


def build_blend(work):
    metadata = work / 'blender-ready' / 'preview.json'
    if not metadata.is_file():
        raise ValueError('Export the aircraft before opening it in Blender.')
    blend = metadata.parent / 'Aircraft.blend'
    if not blend.is_file():
        subprocess.run([
            str(dependency('blender')), '--factory-startup', '-b', '--disable-autoexec',
            '--python-exit-code', '1', '--python', str(ROOT / 'blender_setup.py'),
            '--', str(metadata.parent),
        ], check=True)
    subprocess.Popen([str(dependency('blender')), str(blend)], cwd=metadata.parent,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command')
    for command in ('refresh', 'list', 'doctor'):
        commands.add_parser(command)
    export = commands.add_parser('export')
    export.add_argument('unit')
    export.add_argument('--work')
    export.add_argument('--local-source', action='append', default=[])
    ready = commands.add_parser('prepare')
    ready.add_argument('work', type=Path)
    ready.add_argument('--profile', type=Path, required=True)
    blend = commands.add_parser('blender')
    blend.add_argument('work', type=Path)
    args = parser.parse_args()
    if args.command is None:
        from desktop import launch
        launch()
    elif args.command == 'refresh':
        data = catalogue_update.update(CATALOGUE, progress=lambda msg: print(msg, flush=True))
        print(f"Indexed {len(data['aircraft'])} aircraft from War Thunder {data['source']['version']}.")
    elif args.command == 'list':
        _, data = index()
        if data:
            print('\n'.join(row['unit'] for row in data['aircraft']))
    elif args.command == 'export':
        if not re.fullmatch(r'[a-z0-9_]+', args.unit):
            raise ValueError('Enter a War Thunder aircraft resource ID.')
        export_aircraft(args)
    elif args.command == 'prepare':
        profile, _ = source_steps.load_profile(str(args.profile.resolve()))
        preview.prepare(args.work.resolve(), profile)
    elif args.command == 'blender':
        build_blend(args.work.resolve())
    else:
        for name in ('extractor', 'node', 'parser', 'blender', 'sampler'):
            dependency(name)
        import tkinter
        codec = dependency('oodle', required=False)
        if codec.is_file():
            try:
                open_decoder(codec)
            except OodleUnavailable:
                print('Optional Oodle DLL could not load. Assets using Oodle will need a compatible DLL.')
            else:
                print('Optional Oodle DLL is available.')
        else:
            print('Optional Oodle DLL is absent. Assets using other compression formats can be exported.')
        subprocess.run([str(dependency('node')), '-e', 'if(typeof require("node:zlib").zstdDecompressSync!=="function")process.exit(1)'], check=True)
        print('Exporter dependencies are ready.')


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        sys.exit(str(error))
