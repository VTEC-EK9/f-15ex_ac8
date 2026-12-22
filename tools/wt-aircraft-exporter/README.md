# WT Aircraft Exporter

Export a War Thunder aircraft exterior and its detailed cockpit to textured OBJ on Windows. The exporter saves the original meshes, textures, skeleton and motion data, then prepares a separate copy for Blender.

## Install

Download and extract the Windows setup archive from [GitHub Releases](https://github.com/VTEC-EK9/f-15ex_ac8/releases/tag/wt-exporter-v1.0.3). Double-click `Install.cmd`. The default install folder is `%LOCALAPPDATA%\WTAircraftExporter`.

Setup installs its Python environment and fetches the pinned Node runtime, Dagor Asset Explorer parser, WT extractor and a portable Blender when needed. It can reuse an existing Blender 4.5 or newer.

### Optional Oodle support

You can install and export aircraft without Unreal Engine. For an aircraft whose mesh, textures, or other required assets use Oodle compression, the exporter asks for the x64 file `oo2core_9_win64.dll`. Setup checks for a compatible copy in local Unreal Engine and selected game installations. The Windows build of **Unreal Engine 5.4** from the Epic Games Launcher is one verified source if you need the DLL. In the launcher, go to **Unreal Engine Ã¢â€ â€™ Library**, add a 5.4 engine version, and install it. [Epic's installation guide](https://dev.epicgames.com/documentation/en-us/unreal-engine/install-unreal-engine)

With the default engine location, the file is here.

```text
C:\Program Files\Epic Games\UE_5.4\Engine\Binaries\DotNET\AutomationTool\oo2core_9_win64.dll
```

If setup does not find it automatically, open PowerShell in the extracted setup folder and supply the DLL path. Substitute your Unreal Engine install folder if you chose a custom location.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\Install.ps1 -OodleDll "C:\Program Files\Epic Games\UE_5.4\Engine\Binaries\DotNET\AutomationTool\oo2core_9_win64.dll"
```

Use `-InstallDir` to choose another drive, or pass `-PythonExe` and `-BlenderExe` to reuse existing installations. Leave several GB free for setup and each aircraft's source and output.

## Export an aircraft

1. Open `Launch.cmd` inside the install folder and click **Refresh list**.
2. Choose an aircraft ID such as `mig_29smt_9_19` and click **Export aircraft**. The optional local source folder can supply game files that match the catalogue version.
3. Click **Open in Blender** to build and open the packed Blender file. **Open work folder** shows both OBJ exports.

The **`blender-ready`** folder contains the cleaned OBJ and MTL files and their textures. The exterior shows the gear-down pose when matching rigid wheel animation can be resolved. If only the landing-gear animation requires Oodle and the DLL is absent, the exterior uses the source pose and the OBJ export continues. The log reports which pose was used. The cleaned meshes omit alternate loadout geometry, effect polygons, and detached deforming overlays. The **`exports`** folder holds the full original extraction for inspecting those parts.

The importer uses the production War Thunder catalogue. Availability depends on the variant, cockpit asset and supported texture and mesh formats. Material previews use static textures. In-game display content and gameplay behavior are handled by War Thunder.

## Command line

From an installed copy, run these commands in PowerShell.

```powershell
.\.venv\Scripts\python.exe app.py refresh
.\.venv\Scripts\python.exe app.py export mig_29smt_9_19
.\.venv\Scripts\python.exe app.py blender .\imports\mig_29smt_9_19
```

See [third-party notices](THIRD-PARTY-NOTICES.txt) for the bundled animation sampler and downloaded tools.
