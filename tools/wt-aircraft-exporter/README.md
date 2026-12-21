# WT Aircraft Exporter

Export a War Thunder aircraft exterior and its detailed cockpit to textured OBJ on Windows. The exporter saves the original meshes, textures, skeleton and motion data, then prepares a separate copy for Blender.

## Install

Download and extract the Windows setup archive from [GitHub Releases](https://github.com/VTEC-EK9/f-15ex_ac8/releases/tag/wt-exporter-v1.0.0). Double-click `Install.cmd`. The default install folder is `%LOCALAPPDATA%\WTAircraftExporter`.

Setup installs its Python environment and fetches the pinned Node runtime, Dagor Asset Explorer parser, WT extractor and a portable Blender when needed. It can reuse an existing Blender 4.5 or newer. The Oodle codec comes from a compatible local installation. Setup searches common Steam, War Thunder and Unreal Engine locations. If setup needs the file location, run this from the extracted setup folder.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\Install.ps1 -OodleDll "D:\path\to\oo2core_9_win64.dll"
```

Use `-InstallDir` to choose another drive, or pass `-PythonExe` and `-BlenderExe` to reuse existing installations. Leave several GB free for setup and each aircraft's source and output.

## Export an aircraft

1. Open `Launch.cmd` inside the install folder and click **Refresh list**.
2. Choose an aircraft ID such as `mig_29smt_9_19` and click **Export aircraft**. The optional local source folder can supply game files that match the catalogue version.
3. Click **Open in Blender** to build and open the packed Blender file. **Open work folder** shows both OBJ exports.

The **`blender-ready`** folder contains the cleaned OBJ and MTL files and their textures. The exterior shows the gear-down pose when matching rigid wheel animation can be resolved. The log reports when it uses the source pose. The cleaned meshes omit alternate loadout geometry, effect polygons, and detached deforming overlays. The **`exports`** folder holds the full original extraction for inspecting those parts.

The importer uses the production War Thunder catalogue. Availability depends on the variant, cockpit asset and supported texture and mesh formats. Material previews use static textures. In-game display content and gameplay behavior are handled by War Thunder.

## Command line

From an installed copy, run these commands in PowerShell.

```powershell
.\.venv\Scripts\python.exe app.py refresh
.\.venv\Scripts\python.exe app.py export mig_29smt_9_19
.\.venv\Scripts\python.exe app.py blender .\imports\mig_29smt_9_19
```

See [third-party notices](THIRD-PARTY-NOTICES.txt) for the bundled animation sampler and downloaded tools.
