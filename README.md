# F-15EX for AC8 modding

Download `F-15EX-export.zip` from [GitHub Releases](https://github.com/VTEC-EK9/f-15ex_ac8/releases).

## Archive structure

| Path | Contents |
| --- | --- |
| `README.md` | Archive layout, usage notes, and credits. |
| `F-15EX.blend` | Render-ready Blender scenes for the exterior and cockpit, with packed materials, cameras, and studio lighting. |
| `obj/exterior/` | Exterior OBJ with the outboard pylons mounted, its MTL, and its base-color textures. |
| `obj/cockpit/` | HQ cockpit OBJ, its MTL, and its base-color textures. |
| `render-textures/` | Decoded normal, roughness, and metalness maps, plus `materials.json` for slot assignments. |
| `exports/exterior/` | Full War Thunder exterior export, including alternate mesh groups. |
| `exports/cockpit/` | Full War Thunder HQ cockpit export. |

Each folder under `exports/` contains the compressed source OBJ, material-slot metadata in `export.json`, the original bone hierarchy in `skeleton.json`, motion data in `*_anim.bin` and `*_animtree.bin`, and the decoded source textures. The `receipt.json` files record the source export hashes.

The OBJ materials reference `render-textures/` for surface maps. The Blender file also includes detail normals, glass, and static illumination. Cockpit displays that are generated in-game are shown unpowered.

## WT Aircraft Exporter

[Download the Windows installer](https://github.com/VTEC-EK9/f-15ex_ac8/releases/tag/wt-exporter-v1.0.0) or [view the setup instructions](tools/wt-aircraft-exporter/README.md). The tool exports the exterior and cockpit as textured OBJ files and can open both in Blender.

## Screenshots

![Textured F-15EX exterior in Blender](screenshots/exterior.png)

![F-15EX tandem cockpit in Blender](screenshots/cockpit.png)
