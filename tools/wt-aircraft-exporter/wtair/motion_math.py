"""Build world matrices from decoded rigid animation channels."""
import numpy as np
from scipy.spatial.transform import Rotation

def prs(value):
    result = np.eye(4)
    result[:3, :3] = Rotation.from_quat(value['R']).as_matrix() @ np.diag(value['S'])
    result[:3, 3] = value['P']
    return result


def varying_nodes(frames, tolerance=1e-6):
    """Only nonconstant authored tracks outrank procedural fallback controllers."""
    zero = frames['0']
    return {name for name, value in zero.items()
            if any(name in frame and np.max(np.abs(prs(frame[name]) - prs(value))) > tolerance
                   for frame in frames.values())}


def source_world(skeleton, frames, frame, animated):
    result = {}; by_id = {bone['index']: bone for bone in skeleton}
    if len(by_id) != len(skeleton) or len({b['name'] for b in skeleton}) != len(skeleton):
        raise ValueError('Duplicate source bone identity')
    visiting = set()
    def visit(bone):
        name = bone['name']; values = frames[str(frame)] if name in animated else frames['0']
        if name in result: return result[name]
        if name in visiting: raise ValueError('Cyclic source skeleton')
        visiting.add(name)
        local = prs(values[name]) if name in values else np.asarray(bone['local'])
        result[name] = ((visit(by_id[bone['parent']]) if bone['parent'] >= 0 else np.eye(4)) @ local)
        visiting.remove(name)
        return result[name]
    for bone in skeleton: visit(bone)
    return result
