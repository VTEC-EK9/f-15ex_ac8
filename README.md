# F-15EX for AC8 modding

Download `F-15EX-export.zip` from [GitHub Releases](https://github.com/VTEC-EK9/f-15ex_ac8/releases).

## Archive structure

| Path | Contents |
| --- | --- |
| `README.md` | Archive layout, usage notes, and credits. |
| `F-15EX.blend` | Blender preview with separate exterior and cockpit scenes and packed base-color textures. |
| `obj/exterior/` | Exterior OBJ with the outboard pylons mounted, its MTL, and the base-color textures it references. |
| `obj/cockpit/` | HQ cockpit OBJ, its MTL, and the base-color textures it references. |
| `exports/exterior/` | Full War Thunder exterior export, including alternate mesh groups. |
| `exports/cockpit/` | Full War Thunder HQ cockpit export. |

Each folder under `exports/` contains the compressed source OBJ, material-slot metadata in `export.json`, the original bone hierarchy in `skeleton.json`, motion data in `*_anim.bin` and `*_animtree.bin`, and the decoded source textures. The `receipt.json` files record the source export hashes.



