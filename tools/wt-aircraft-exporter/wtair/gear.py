"""Evaluate a gear-down static pose from the exported WT rigid tracks."""
import json
import re
import subprocess

import numpy as np

from .motion_math import source_world
from .oodle import OodleUnavailable
from .wt_motion import decode


def gear_down(source, cache, report):
    if set(report['motion']) != {'anim', 'animtree'}:
        return {}, 'No landing gear animation resource'
    try:
        decode(source, cache)
        frames = json.loads((cache / 'keyframes.json').read_text())['frames']
        skeleton = json.loads((source / 'skeleton.json').read_text())
        motion_nodes = {name for name in frames['0']
                        if re.match(r'^(gear[_0-9]|wheel(?:[_0-9]|$)|landing_light)', name, re.I)}
        wheels = {name for name in motion_nodes if re.match(r'^wheel(?:[_0-9]|$)', name, re.I)}
        if not motion_nodes or len(wheels) < 2:
            return {}, 'No complete rigid wheel tracks'
        original = source_world(skeleton, {'0': {}}, 0, set())
        poses = []
        for index in (0, 100):
            values = {name: frames[str(index)][name] for name in motion_nodes}
            poses.append(source_world(skeleton, {'0': values}, 0, set()))
        wheels &= original.keys()
        if len(wheels) < 2:
            return {}, 'No matching rigid wheels in the source skeleton'
        heights = [np.median([pose[name][1, 3] for name in wheels]) for pose in poses]
        if abs(heights[0] - heights[1]) < .10:
            return {}, 'Landing gear travel could not be resolved'
        chosen = poses[int(heights[1] < heights[0])]
        reflect = np.diag((1, 1, -1, 1))
        transforms = {}
        for group in report['objects']:
            name = group['name']
            if group['skinned'] or name not in original:
                continue
            matrix = reflect @ chosen[name] @ np.linalg.inv(original[name]) @ reflect
            if not np.allclose(matrix, np.eye(4), atol=1e-4):
                transforms[name] = matrix
        return transforms, 'Gear-down pose from WT animation'
    except OodleUnavailable:
        return {}, 'Using source pose because landing-gear motion requires Oodle'
    except (ValueError, KeyError, OSError, subprocess.SubprocessError, np.linalg.LinAlgError) as error:
        return {}, f'Using source pose because gear decoding failed ({error})'
