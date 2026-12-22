"""Export the named Dagor models, original skeletons and referenced textures."""

import gzip
import json
from pathlib import Path
import re
import shutil
import struct
import sys

from .wt_source import digest, scoped_path, write_json
from .runtime import dependency
from . import decoder
from .oodle import OodleUnavailable


def export_model(source, output, spec):
    def run(GameResDesc, AssetCacher, GameResourcePack, DynModel, GeomNodeTree, DDSxTexturePack2):
        resource = spec["resource"]
        archive = None if spec.get('resources') else GameResourcePack(str(scoped_path(source, spec["pack"])))
        desc = GameResDesc(str(scoped_path(source, spec["descriptor"])))
        desc.loadDataBlock()
        AssetCacher.appendGameResDesc(desc)
        if spec.get('resources'):
            assets=[]
            for name,cls in ((resource,DynModel),(resource+'_skeleton',GeomNodeTree)):
                record=spec['resources'][name];path=scoped_path(source,record['path'])
                if digest(path)!=record['sha256'] or path.stat().st_size!=record['bytes']:
                    raise ValueError('Pinned model resource changed: '+name)
                assets.append(cls(str(path),name=name,size=record['bytes'],offset=0))
            model,skeleton=assets
        else:
            skeleton = archive.getResourceByName(resource + "_skeleton")
            model = archive.getResourceByName(resource)
        if not isinstance(model, DynModel) or not isinstance(skeleton, GeomNodeTree):
            raise ValueError(f"Resource classes do not match a model and skeleton: {resource}")
        AssetCacher.cacheAsset(skeleton)
        AssetCacher.cacheAsset(model)
        materials = {}
        for name, kind, prefix in (("getModelMaterials", "rigid", "r"),
                                   ("getSkinnedMaterials", "skinned", "s")):
            original = getattr(desc, name)

            def indexed(model_name, read=original, kind=kind, prefix=prefix):
                values = read(model_name)
                for index, material in enumerate(values):
                    slot = f"WT_{prefix}{index:03d}"
                    materials[slot] = {
                        "slot_name": slot, "index": index, "kind": kind,
                        "original_name": material.getName(), "shader_class": material.cls,
                        "texture_names": material.textures,
                        "shader_parameters": str(material.par),
                        "texture_slots": getattr(material, '_MaterialData__textureSlots', []),
                    }
                    material.setName(slot)
                return values

            setattr(desc, name, indexed)

        mesh = model.getModel(0)
        faces = mesh.getFaceCount()
        if faces <= 0:
            raise ValueError(f"Empty mesh: {resource}")
        mesh.exportObj(str(output), exportTexture=False)
        nodes = [{"name": n.name, "index": n.idx,
                  "parent": n.parent.idx if n.parent else -1, "local": n.tm, "world": n.wtm}
                 for n in skeleton.getNodes()]
        write_json(output / "skeleton.json", nodes)
        objects = [{"name": obj.name, "faces": obj.faceCount, "skinned": obj.skinned,
                    "materials": list(dict.fromkeys(obj.materials.values()))} for obj in mesh]
        textures = export_textures(source, output, spec, materials, DDSxTexturePack2)
        motion = export_motion(source, output, spec, archive) if archive else {}
        obj = output / f"{resource}_0.obj"
        if not obj.is_file():
            raise ValueError(f"Exporter did not produce the expected OBJ for {resource}")
        compressed = obj.with_suffix(".obj.gz")
        with obj.open("rb") as src, gzip.open(compressed, "wb", compresslevel=3) as dst:
            shutil.copyfileobj(src, dst, length=4 * 1024 * 1024)
        obj.unlink()
        report = {
            "resource": resource, "archive": spec["pack"], "faces": faces, "bones": len(nodes),
            "objects": objects, "materials": list(materials.values()),
            "textures": textures, "motion": motion, "obj": compressed.name,
            "scope": "WT source geometry and raw bind pose; not an AC8 player rig",
        }
        write_json(output / "export.json", report)
        print(f"{resource}: {faces:,} faces, {len(nodes)} nodes, {len(textures['decoded'])} textures",
              flush=True)

    decoder.main([str(source), str(dependency("oodle", required=False)), str(dependency("node")), str(output)],
                 parser_source=dependency("parser"), resource_export=run)


def export_textures(source, output, spec, materials, pack_class):
    from .texture_contract import export_images, dagor_dds

    required = {name.lower().rstrip("*") for material in materials.values()
                for name in material["texture_names"] if name}
    decoded = {}
    directory = output / "textures"
    directory.mkdir()
    selected = {}
    if spec.get('texture_resources'):
        from parse.material import DDSx
        for name,record in spec['texture_resources'].items():
            path=scoped_path(source,record['path'])
            if digest(path)!=record['sha256']:raise ValueError('Pinned texture resource changed: '+name)
            texture=DDSx(str(path));header=texture._DDSx__header
            selected[name]=(header.w*header.h,record['pack'],texture)
    for path in spec["textures"]:
        for texture in pack_class(str(scoped_path(source, path))).getPackedFiles():
            name = texture.name.lower()
            if name not in required:
                continue
            if not re.fullmatch(r"[a-z0-9_.-]+", name):
                raise ValueError(f"Unsafe texture name: {name}")
            header = texture._DDSx__header
            pixels = header.w * header.h
            if pixels > selected.get(name, (0, None, None))[0]:
                selected[name] = (pixels, path, texture)
    # Packs can contain both HQ images and thumbnails for other materials. A
    # pack's overall priority must never decide an individual texture's quality.
    for name, (_, path, texture) in sorted(selected.items()):
        dds = directory / (name + ".dds")
        dds.write_bytes(dagor_dds(texture))
        png = directory / (name + ".png")
        preview = directory / 'previews' / (name + '.png')
        try:dimensions = export_images(dds, png, preview)
        except Exception as exc:raise ValueError(f'Failed to decode WT texture {name} from {path}: {exc}') from exc
        expected = spec.get('texture_dimensions', {}).get(name)
        if expected and dimensions['source_size'] != expected:
            raise ValueError(f'Texture {name} decoded at {dimensions["source_size"]}, catalogue requires {expected}')
        dds.unlink()
        decoded[name] = {"path": png.relative_to(output).as_posix(), "source_pack": path,
                         'preview_path': preview.relative_to(output).as_posix(), **dimensions}
    return {"decoded": decoded, "missing": sorted(required - decoded.keys())}


def export_motion(source, output, spec, archive):
    """Retain the exact native animtree/A2D blobs for later channel calibration."""
    path = scoped_path(source, spec["pack"])
    resource = spec["resource"]
    result = {}
    with path.open("rb") as stream:
        header = stream.read(40)
        if header[:4] not in (b"GRP2", b"GRP3"):
            raise ValueError(f"Unexpected GRP format: {path}")
        entries, count = struct.unpack_from("<II", header, 32)
        for suffix in ("anim", "animtree"):
            name = f"{resource}_{suffix}"
            try:
                index = archive.getRealResId(name)
            except ValueError:
                continue
            stream.seek(entries + index * 12 + 4)
            start = struct.unpack("<I", stream.read(4))[0]
            if index + 1 == count:
                end = path.stat().st_size
            else:
                stream.seek(entries + (index + 1) * 12 + 4)
                end = struct.unpack("<I", stream.read(4))[0]
            if not 40 <= start < end <= path.stat().st_size or end - start > 16 * 1024 * 1024:
                raise ValueError(f"Invalid native motion range: {name}")
            stream.seek(start)
            target = output / (name + ".bin")
            target.write_bytes(stream.read(end - start))
            result[suffix] = {"file": target.name, "sha256": digest(target), "bytes": end - start}
    return result


if __name__ == "__main__":
    spec_path, source, output = map(Path, sys.argv[1:])
    try:
        export_model(source, output, json.loads(spec_path.read_text(encoding="utf-8")))
    except OodleUnavailable as error:
        sys.exit(f"Error: {error}")
