"""Prepare clean, textured OBJ copies for Blender or another OBJ reader."""
from array import array
import gzip
import json
from pathlib import Path
import re
from shutil import copyfile
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image

from .gear import gear_down
from .surface_maps import packed_maps

HIDDEN_SHADERS = {'aces_weapon_fire', 'dynamic_null', 'glass_crack', 'propeller_front'}
HELPER = re.compile(r'^(?:jet_flame|gunfire|flare_dop|prop[0-9_])|_dm$', re.I)
COCKPIT_SHARED = re.compile(r'^(?:cockpit|blister|canopy|seat|windscreen)', re.I)


def clean_obj(source, domain, report, shared, exclude, transforms, target):
    specs = {entry['slot_name']: entry for entry in report['materials']}
    groups = {entry['name']: entry for entry in report['objects']}
    positions, uvs, normals = (array('d') for _ in range(3))
    vertices = {}
    slots = set()
    with TemporaryDirectory(dir=target.parent) as folder:
        faces_file = Path(folder) / 'faces.txt'
        group = slot = None
        visible = False
        last_group = last_slot = None
        triangles = 0
        with gzip.open(source / report['obj'], 'rt', encoding='utf-8-sig') as mesh, faces_file.open('w', encoding='utf-8') as faces:
            for line in mesh:
                fields = line.split()
                if not fields:
                    continue
                tag = fields[0]
                if tag == 'v':
                    positions.extend(map(float, fields[1:4]))
                elif tag == 'vt':
                    uvs.extend(map(float, fields[1:3]))
                elif tag == 'vn':
                    normals.extend(map(float, fields[1:4]))
                elif tag in ('g', 'o'):
                    group = ' '.join(fields[1:])
                    if group not in groups:
                        raise ValueError(f'Unknown OBJ group {group}')
                    visible = not (groups[group]['skinned'] or HELPER.search(group))
                    if domain == 'exterior':
                        visible = visible and group != '@root' and not exclude.search(group)
                    elif group in shared:
                        visible = visible and bool(COCKPIT_SHARED.search(group))
                elif tag == 'usemtl':
                    slot = fields[1]
                elif tag == 'f' and visible and specs[slot]['shader_class'] not in HIDDEN_SHADERS:
                    if group != last_group:
                        faces.write(f'g {group}\n')
                        last_group, last_slot = group, None
                    if slot != last_slot:
                        faces.write(f'usemtl {slot}\n')
                        last_slot = slot
                    slots.add(slot)
                    ids = []
                    for token in fields[1:]:
                        v, uv, n = map(int, token.split('/'))
                        if v != uv or v != n or v < 1:
                            raise ValueError('Expected positive unified OBJ indices')
                        key = (v - 1, group if group in transforms else None)
                        if key not in vertices:
                            vertices[key] = len(vertices) + 1
                        idx = vertices[key]
                        ids.append(f'{idx}/{idx}/{idx}')
                    faces.write('f ' + ' '.join(ids) + '\n')
                    triangles += len(ids) - 2
        if not triangles:
            raise ValueError(f'No renderable {domain} faces')
        indices = np.array([i for i, _ in vertices])
        pos = np.asarray(positions).reshape(-1, 3)[indices]
        norm = np.asarray(normals).reshape(-1, 3)[indices]
        uv = np.asarray(uvs).reshape(-1, 2)[indices]
        affected = {}
        for row, (_, owner) in enumerate(vertices):
            if owner is not None:
                affected.setdefault(owner, []).append(row)
        for owner, rows in affected.items():
            mx = transforms[owner]
            linear = mx[:3, :3]
            pos[rows] = pos[rows] @ linear.T + mx[:3, 3]
            norm[rows] = norm[rows] @ np.linalg.inv(linear)
            lengths = np.linalg.norm(norm[rows], axis=1)
            norm[rows] /= np.maximum(lengths, 1e-12)[:, None]
        with target.open('w', encoding='utf-8', newline='\n') as output:
            output.write(f'mtllib {target.with_suffix(".mtl").name}\n')
            for prefix, array_data in (('v', pos), ('vt', uv), ('vn', norm)):
                for row in array_data:
                    output.write(prefix + ' ' + ' '.join(f'{value:.8g}' for value in row) + '\n')
            with faces_file.open(encoding='utf-8') as stream:
                from shutil import copyfileobj
                copyfileobj(stream, output)
    return slots, triangles


def write_mtl(source, report, slots, path):
    decoded = report['textures']['decoded']
    material = {entry['slot_name']: entry for entry in report['materials']}
    textures = path.parent / 'textures'
    textures.mkdir(exist_ok=True)
    converted = {}
    with TemporaryDirectory(dir=path.parent) as temp, path.open('w', encoding='utf-8', newline='\n') as out:
        for slot in sorted(slots):
            record = material[slot]
            shader = record['shader_class']
            sources = record['texture_slots']
            params = dict(line.split('=', 1) for line in record['shader_parameters'].splitlines() if '=' in line)
            glass = 'glass' in shader
            color = '.29 .35 .39' if glass else '1 1 1'
            opacity = float(params.get('opacity', .17)) if glass else 1
            out.write(f'newmtl {slot}\nKd {color}\nd {opacity:.3f}\nillum 2\n')
            base = (sources[0] or '').lower().rstrip('*') if sources else ''
            if base in decoded and not glass:
                src = source / decoded[base]['path']
                copyfile(src, textures / src.name)
                out.write(f'map_Kd textures/{src.name}\n')
                if 'atest' in params or shader == 'dynamic_alpha_blend':
                    alpha = src.stem + '_Opacity.png'
                    with Image.open(src) as image:
                        channel = image.convert('RGBA').getchannel('A')
                        if 'atest' in params:
                            threshold = float(params['atest'])
                            channel = channel.point(lambda value: 255 if value > threshold else 0)
                        channel.save(textures / alpha)
                    out.write(f'map_d textures/{alpha}\n')
            packed = (sources[2] or '').lower().rstrip('*') if len(sources) > 2 else ''
            if packed in decoded and shader == 'dynamic_masked_chrome_bump':
                if packed not in converted:
                    src = source / decoded[packed]['path']
                    result = packed_maps(src, temp, slopes=False)
                    names = [f'{packed}_{kind}.png' for kind in ('Normal', 'Roughness', 'Metallic')]
                    copyfile(result['normal'], textures / names[0])
                    with Image.open(result['masks']) as image:
                        image.getchannel('G').save(textures / names[1])
                        image.getchannel('R').save(textures / names[2])
                    converted[packed] = names
                for token, name in zip(('map_Bump', 'map_Pr', 'map_Pm'), converted[packed]):
                    out.write(f'{token} textures/{name}\n')
            out.write('\n')


def prepare(work, profile, progress=print):
    output = work / 'blender-ready'
    if output.exists():
        raise FileExistsError(f'This project already has a Blender-ready export at {output}.')
    reports = {domain: json.loads((work / 'exports' / domain / 'export.json').read_text())
               for domain in ('exterior', 'cockpit')}
    exclude = re.compile(profile.get('preview', {}).get('exterior_exclude', '(?!)'))
    shared = {entry['name'] for entry in reports['exterior']['objects']}
    metadata = {}
    with TemporaryDirectory(prefix='.preview-', dir=work) as directory:
        stage = Path(directory) / 'blender-ready'
        for domain, report in reports.items():
            source = work / 'exports' / domain
            folder = stage / domain
            folder.mkdir(parents=True)
            transforms, status = gear_down(source, work / 'motion-cache' / domain, report) if domain == 'exterior' else ({}, 'Cockpit source pose')
            progress(f'{domain.title()}: {status}')
            model = folder / f"{profile['unit']}_{domain}.obj"
            slots, count = clean_obj(source, domain, report, shared, exclude, transforms, model)
            write_mtl(source, report, slots, model.with_suffix('.mtl'))
            metadata[domain] = {'obj': model.relative_to(stage).as_posix(), 'triangles': count, 'pose': status,
                                'transformed_groups': sorted(transforms)}
        (stage / 'preview.json').write_text(json.dumps(metadata, indent=2) + '\n', encoding='utf-8')
        stage.rename(output)
    return output
