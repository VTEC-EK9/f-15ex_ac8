"""Decode a WT export's controller graph and ACL tracks without aircraft names."""
import ctypes
import json
import struct
import subprocess
from pathlib import Path
from .wt_source import digest, write_json
from .runtime import dependency


def graph(raw):
    size = struct.unpack_from('<I', raw, 4)[0]
    b = raw[8:8+size]
    if len(b) != size: raise ValueError('Truncated WT controller graph')
    u32 = lambda p: struct.unpack_from('<I', b, p)[0]
    u64 = lambda p: struct.unpack_from('<Q', b, p)[0]
    cstr = lambda p: b[p:b.index(b'\0', p)].decode()
    nm = u32(32); sp, count = u32(nm), u32(nm+4)
    names = [cstr(u64(sp+i*8)) for i in range(count)]
    def block(p):
        pp, pc, bp, bc = u32(p), u32(p+4), u32(p+16), u32(p+20)
        if u32(p+32) != nm: raise ValueError('WT graph name table mismatch')
        name = struct.unpack_from('<i', b, p+40)[0]; params = []
        for i in range(pc):
            q = pp+i*8; value, n, kind = struct.unpack_from('<IHH', b, q)
            if kind == 1: value = cstr(nm+value)
            elif kind == 3: value = struct.unpack_from('<f', b, q)[0]
            elif kind == 9: value = bool(value)
            elif kind == 2: value = struct.unpack_from('<i', b, q)[0]
            elif kind in (4,5,6): value = struct.unpack_from('<'+'f'*(kind-2), b, nm+value)
            else: value = dict(type=kind, raw=value)
            params.append([names[n], value])
        return dict(name=names[name] if name >= 0 else None, params=params,
                    blocks=[block(bp+i*48) for i in range(bc)])
    return block(0)


def decode(source, output):
    source, output = Path(source), Path(output)
    spec = json.loads((source/'export.json').read_text())
    files = {k:source/v['file'] for k,v in spec['motion'].items()}
    if set(files) != {'anim', 'animtree'}:
        raise ValueError('Need both WT anim and animtree resources')
    inputs = {k:digest(p) for k,p in files.items()}
    sampler = dependency('sampler')
    dll_path = dependency('oodle')
    inputs.update(sampler=digest(sampler), decoder=digest(Path(__file__)), oodle=digest(dll_path))
    receipt = output/'receipt.json'
    if receipt.exists():
        r = json.loads(receipt.read_text())
        if r['inputs'] == inputs and all(digest(output/n)==sha for n,sha in r['files'].items()):
            return
        raise ValueError('Motion cache changed; choose a fresh analysis directory')
    output.mkdir(parents=True, exist_ok=True)
    write_json(output/'animtree.json', graph(files['animtree'].read_bytes()))
    raw = files['anim'].read_bytes(); block, size = struct.unpack_from('<II', raw)
    if block >> 30 != 2 or size > 128*1024*1024:
        raise ValueError('Unsupported WT animation compression')
    data = raw[8:4+(block&0x3fffffff)]
    dll = ctypes.CDLL(str(dll_path)); fn = dll.OodleLZ_Decompress
    fn.restype = ctypes.c_ssize_t
    fn.argtypes = [ctypes.c_void_p,ctypes.c_size_t,ctypes.c_void_p,ctypes.c_size_t,
        ctypes.c_int,ctypes.c_int,ctypes.c_int,ctypes.c_void_p,ctypes.c_size_t,
        ctypes.c_void_p,ctypes.c_void_p,ctypes.c_void_p,ctypes.c_size_t,ctypes.c_int]
    dest = ctypes.create_string_buffer(size)
    if fn(data,len(data),dest,size,1,1,0,None,0,None,None,None,0,3) != size:
        raise ValueError('WT animation decompression failed')
    a2d = dest.raw
    if a2d[:4] != b'ANIM': raise ValueError('Not an ANIM resource')
    length = struct.unpack_from('<I', a2d,12)[0]; b = a2d[16:16+length]; dd = a2d[16+length:]
    channels = []; tracks = set()
    for group in range(3):
        cp, cn = struct.unpack_from('<II', dd, group*16)
        for i in range(cn):
            track, index, n, kind, weights, names = struct.unpack_from('<QQIIQQ', b, cp+i*40)
            nodes = []
            for j in range(n):
                p = struct.unpack_from('<Q', b, names+j*8)[0]
                nodes.append(dict(name=b[p:b.index(b'\0',p)].decode(),
                                  track=struct.unpack_from('<H',b,index+j*2)[0]))
            channels.append(dict(kind=kind, offset=track, nodes=nodes)); tracks.add(track)
    frames = {}
    for offset in sorted(tracks):
        length = struct.unpack_from('<I', b, offset)[0]
        acl = output/f'tracks-{offset}.acl'; acl.write_bytes(b[offset:offset+length])
        result = subprocess.run([str(sampler), str(acl)], capture_output=True, text=True, check=True)
        mapping = {k:{} for k in ('P','R','S')}
        for c in channels:
            if c['offset'] != offset: continue
            target = {1:'P',2:'S',5:'R'}.get(c['kind'])
            if target is None: raise ValueError('Unsupported ACL channel kind')
            for n in c['nodes']: mapping[target].setdefault(n['track'],[]).append(n['name'])
        frame = None
        for line in result.stdout.splitlines():
            values = line.split()
            if not values: continue
            if values[0] == 'FRAME':
                frame = values[1]; frames.setdefault(frame,{})
            else:
                if frame is None: raise ValueError('ACL sample before frame header')
                target, index = values[0], int(values[1]); value = list(map(float,values[2:]))
                for node in mapping[target].get(index,[]):
                    track = frames[frame].setdefault(node,{})
                    if target in track: raise ValueError('Ambiguous overlapping ACL channels')
                    track[target] = value
        acl.unlink()
    if '0' not in frames or '100' not in frames: raise ValueError('Incomplete source animation domain')
    for f in frames.values():
        for n in f.values():
            n.setdefault('P',[0,0,0]); n.setdefault('R',[0,0,0,1]); n.setdefault('S',[1,1,1])
    (output/'keyframes.json').write_text(json.dumps(dict(frames=frames), separators=(',',':')))
    write_json(output/'channels.json', dict(channels=channels))
    write_json(receipt, dict(inputs=inputs, files={n:digest(output/n)
        for n in ('animtree.json','keyframes.json','channels.json')}))
