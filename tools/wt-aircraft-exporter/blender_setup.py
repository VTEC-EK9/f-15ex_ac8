"""Build a textured Blender file from the installer's portable OBJ outputs."""
import json
from pathlib import Path
import sys

import bpy
from mathutils import Vector

root = Path(sys.argv[-1])
preview = json.loads((root / 'preview.json').read_text())
bpy.ops.wm.read_factory_settings(use_empty=True)
exterior = bpy.context.window.scene
scenes = {'exterior': exterior, 'cockpit': bpy.data.scenes.new('Cockpit')}
for domain, scene in scenes.items():
    bpy.context.window.scene = scene
    scene.name = domain.title()
    bpy.ops.wm.obj_import(filepath=str(root / preview[domain]['obj']), forward_axis='NEGATIVE_Z',
                          up_axis='Y', use_split_objects=False, use_split_groups=True)
    for obj in scene.objects:
        obj.select_set(False)
    bpy.context.view_layer.objects.active = None
    corners = [obj.matrix_world @ Vector(v) for obj in scene.objects if obj.type == 'MESH' for v in obj.bound_box]
    if not corners:
        raise ValueError(f'No {domain} geometry imported')
    lo = Vector(tuple(min(v[i] for v in corners) for i in range(3)))
    hi = Vector(tuple(max(v[i] for v in corners) for i in range(3)))
    center = (lo + hi) * .5
    span = max(hi - lo)
    camera = bpy.data.objects.new(f'{domain.title()} camera', bpy.data.cameras.new('Inspection camera'))
    scene.collection.objects.link(camera)
    heading = Vector((1.4, -1, .65) if domain == 'exterior' else (-1.15, -.85, 1.28))
    camera.location = center + span * heading.normalized() * 1.8
    camera.rotation_euler = (center - camera.location).to_track_quat('-Z', 'Y').to_euler()
    camera.data.type = 'ORTHO'
    camera.data.ortho_scale = span * 1.2
    scene.camera = camera
    scene['Export pose'] = preview[domain]['pose']
for image in bpy.data.images:
    if image.source != 'FILE':
        continue
    suffix = Path(image.filepath).stem.lower()
    if suffix.endswith(('_roughness', '_metallic', '_normal', '_opacity')):
        image.colorspace_settings.name = 'Non-Color'
    image.pack()
    relative = Path(bpy.path.abspath(image.filepath)).resolve().relative_to(root.resolve()).as_posix()
    image.filepath_raw = '//' + '_' * 900
    image.filepath_raw = '//' + relative
    for record in image.packed_files:
        record.filepath = '//' + '_' * 900
        record.filepath = '//' + relative
for screen in bpy.data.screens:
    for area in screen.areas:
        if area.type == 'VIEW_3D':
            area.spaces.active.shading.type = 'MATERIAL'
            area.spaces.active.overlay.show_overlays = False
            area.spaces.active.region_3d.view_perspective = 'CAMERA'
            area.spaces.active.region_3d.view_camera_zoom = 9
        for space in area.spaces:
            if space.type == 'FILE_BROWSER' and space.params:
                space.params.directory = b'/' + b'_' * 1000
                space.params.directory = b'//'
bpy.context.window.scene = exterior
bpy.ops.wm.save_as_mainfile(filepath=str(root / 'Aircraft.blend'), relative_remap=False)
