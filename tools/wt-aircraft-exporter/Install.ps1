[CmdletBinding()]
param(
    [string]$InstallDir = (Join-Path $env:LOCALAPPDATA 'WTAircraftExporter'),
    [string]$OodleDll,
    [string]$PythonExe,
    [string]$BlenderExe
)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
if ([Runtime.InteropServices.RuntimeInformation]::OSArchitecture -ne 'X64') {
    throw 'This installer needs 64-bit x86 Windows.'
}
$InstallDir = [IO.Path]::GetFullPath($InstallDir)
$sourceRoot = (Resolve-Path -LiteralPath $PSScriptRoot).Path
if ($InstallDir.TrimEnd('\') -eq $sourceRoot.TrimEnd('\')) { throw 'Choose an install folder outside the extracted setup folder.' }
$runtime = Join-Path $InstallDir 'runtime'
$downloads = Join-Path $runtime 'downloads'
New-Item -ItemType Directory -Force -Path $downloads | Out-Null

function Get-VerifiedDownload([string]$Uri, [string]$Name, [string]$Sha256) {
    $file = Join-Path $downloads $Name
    if (!(Test-Path -LiteralPath $file) -or (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash -ne $Sha256) {
        Write-Host "Downloading $Name"
        $partial = "$file.part"
        Invoke-WebRequest -UseBasicParsing -Uri $Uri -OutFile $partial
        if ((Get-FileHash -LiteralPath $partial -Algorithm SHA256).Hash -ne $Sha256) {
            throw "The download checksum did not match for $Name."
        }
        Move-Item -LiteralPath $partial -Destination $file -Force
    }
    return $file
}

function Install-Zip([string]$Uri, [string]$Name, [string]$Hash, [string]$ArchiveRoot, [string]$Destination, [string]$Expected) {
    $target = Join-Path $runtime $Destination
    $expectedFile = Join-Path $target $Expected
    if (Test-Path -LiteralPath $expectedFile -PathType Leaf) { return }
    $archive = Get-VerifiedDownload $Uri $Name $Hash
    $scratch = Join-Path $runtime ("extract-" + [Guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $scratch | Out-Null
    try {
        Expand-Archive -LiteralPath $archive -DestinationPath $scratch
        $payload = if ($ArchiveRoot) { Join-Path $scratch $ArchiveRoot } else { $scratch }
        if (!(Test-Path -LiteralPath (Join-Path $payload $Expected) -PathType Leaf)) { throw "Unexpected layout in $Name." }
        New-Item -ItemType Directory -Path $target -Force | Out-Null
        Get-ChildItem -LiteralPath $payload -Force | ForEach-Object {
            Copy-Item -LiteralPath $_.FullName -Destination $target -Recurse -Force
        }
        if (!(Test-Path -LiteralPath $expectedFile -PathType Leaf)) { throw "Installation failed for $Name." }
        Remove-Item -LiteralPath $archive
    } finally {
        $resolvedScratch = (Resolve-Path -LiteralPath $scratch).Path
        $resolvedRuntime = (Resolve-Path -LiteralPath $runtime).Path
        if ([IO.Path]::GetDirectoryName($resolvedScratch) -ne $resolvedRuntime) {
            throw 'Unexpected extraction directory.'
        }
        Remove-Item -LiteralPath $resolvedScratch -Recurse -Force
    }
}

function Find-Oodle {
    $steamPaths = @((Get-ItemProperty 'HKCU:\Software\Valve\Steam' -ErrorAction SilentlyContinue).SteamPath)
    $roots = @((Join-Path ${env:ProgramFiles(x86)} 'Steam'), $steamPaths) | Where-Object { $_ } | Select-Object -Unique
    $libraries = @($roots)
    foreach ($steam in $roots) {
        $config = Join-Path $steam 'steamapps/libraryfolders.vdf'
        if (Test-Path -LiteralPath $config) {
            foreach ($line in Get-Content -LiteralPath $config) {
                if ($line -match '^\s*"path"\s+"([^"]+)"') { $libraries += $Matches[1].Replace('\\', '\') }
            }
        }
    }
    $games = foreach ($library in $libraries | Select-Object -Unique) {
        Join-Path $library 'steamapps/common/War Thunder'
        Join-Path $library 'steamapps/common/ACE COMBAT 8'
    }
    $games += Join-Path ${env:ProgramFiles(x86)} 'WarThunder'
    $games += Join-Path $env:LOCALAPPDATA 'Gaijin/Program Files (x86)/WarThunder'
    $games += @(Get-ChildItem -Path "$env:ProgramFiles/Epic Games/UE_*" -Directory -ErrorAction SilentlyContinue |
        ForEach-Object FullName)
    foreach ($game in $games | Select-Object -Unique) {
        if (Test-Path -LiteralPath $game -PathType Container) {
            $preferred = Join-Path $game 'Engine/Binaries/DotNET/AutomationTool/oo2core_9_win64.dll'
            if ((Test-Path -LiteralPath $preferred -PathType Leaf) -and (Test-Oodle $preferred)) { return $preferred }
            $candidates = Get-ChildItem -LiteralPath $game -Recurse -File -Filter 'oo2core_9_win64.dll' -ErrorAction SilentlyContinue
            foreach ($candidate in $candidates) {
                if ($candidate.FullName -ne $preferred -and (Test-Oodle $candidate.FullName)) { return $candidate.FullName }
            }
        }
    }
}

if (!$PythonExe) {
    $launcher = Get-Command py.exe -ErrorAction SilentlyContinue
    if ($launcher) {
        $oldPreference = $ErrorActionPreference
        $ErrorActionPreference = 'Continue'
        $candidate = & $launcher.Source -3.11 -c 'import sys; print(sys.executable)' 2>$null
        $ErrorActionPreference = $oldPreference
        if ($LASTEXITCODE -eq 0 -and $candidate) { $PythonExe = $candidate.Trim() }
    }
}
if (!$PythonExe) {
    $pythonRoot = Join-Path $env:LOCALAPPDATA 'Programs/Python/Python311'
    $PythonExe = Join-Path $pythonRoot 'python.exe'
    if (!(Test-Path -LiteralPath $PythonExe -PathType Leaf)) {
        $installer = Get-VerifiedDownload 'https://www.python.org/ftp/python/3.11.9/python-3.11.9-amd64.exe' 'python-3.11.9-amd64.exe' '5ee42c4eee1e6b4464bb23722f90b45303f79442df63083f05322f1785f5fdde'
        $process = Start-Process -FilePath $installer -ArgumentList @('/quiet', 'InstallAllUsers=0', 'Include_launcher=0', 'Include_pip=1', 'Include_tcltk=1', 'Include_test=0', 'PrependPath=0') -WindowStyle Hidden -Wait -PassThru
        if ($process.ExitCode -ne 0) { throw "Python installer returned $($process.ExitCode)." }
        Remove-Item -LiteralPath $installer
    }
}
& $PythonExe -c "import struct,sys,tkinter; assert sys.version_info[:2]==(3,11) and struct.calcsize('P')==8"
if ($LASTEXITCODE -ne 0) { throw 'Use 64-bit Python 3.11 with Tcl/Tk installed.' }

function Test-Oodle([string]$Path) {
    $probe = @'
import ctypes
import sys

try:
    getattr(ctypes.CDLL(sys.argv[1]), 'OodleLZ_Decompress')
except (AttributeError, OSError):
    sys.exit(1)
'@
    & $PythonExe -I -c $probe $Path
    return ($LASTEXITCODE -eq 0)
}

$codec = Join-Path $runtime 'oo2core_9_win64.dll'
if ($OodleDll) {
    $OodleDll = (Resolve-Path -LiteralPath $OodleDll.Trim('"')).Path
    if ((Split-Path -Leaf $OodleDll) -ine 'oo2core_9_win64.dll' -or !(Test-Oodle $OodleDll)) {
        throw 'This Oodle DLL could not be loaded by x64 Python. Use the DLL from an Unreal Engine 5.4 Windows installation.'
    }
} elseif (!(Test-Path -LiteralPath $codec -PathType Leaf) -or !(Test-Oodle $codec)) {
    $OodleDll = Find-Oodle
    if (!$OodleDll) {
        throw 'No compatible Oodle DLL was found. Install Unreal Engine 5.4 through Epic Games Launcher, then run setup again. See README.md for the file path and -OodleDll.'
    }
}
if ($OodleDll -and $OodleDll -ne $codec) {
    Copy-Item -LiteralPath $OodleDll -Destination $codec -Force
}
$python = Join-Path $InstallDir '.venv/Scripts/python.exe'
if (!(Test-Path -LiteralPath $python -PathType Leaf)) {
    & $PythonExe -m venv (Join-Path $InstallDir '.venv')
    if ($LASTEXITCODE -ne 0) { throw 'Could not create the Python environment.' }
}
& $python -m pip install --disable-pip-version-check --no-cache-dir --timeout 90 --retries 5 -r (Join-Path $sourceRoot 'requirements.txt')
if ($LASTEXITCODE -ne 0) { throw 'Python dependency installation failed.' }

Install-Zip 'https://nodejs.org/dist/v24.22.1/node-v24.22.1-win-x64.zip' 'node-v24.22.1-win-x64.zip' 'd2046d28c2c3dcd211ac5145c0bf30e2047ef9dfb306693c8c6e2eccd8b95fa5' 'node-v24.22.1-win-x64' 'node' 'node.exe'
Install-Zip 'https://codeload.github.com/quentin-dh/Dagor-Asset-Explorer/zip/1f0d1e04ded04bf9b28e8d5be93cb79714f505d3' 'dagor-parser.zip' '0739a3ceeba1c5e1a57d5ddde7959734200e747e3cb880ee35ddb774cd7e20f6' 'Dagor-Asset-Explorer-1f0d1e04ded04bf9b28e8d5be93cb79714f505d3' 'dagor' 'src/dae/util/fileread.py'
Install-Zip 'https://github.com/Warthunder-Open-Source-Foundation/wt_ext_cli/releases/download/v0.6.6/wt_ext_cli-x86_64-pc-windows-msvc.zip' 'wt_ext_cli-x64.zip' '2e7593535f341ae88956583a9ba6aada3500d153f4c4a26196cae89ecdb685af' '' 'extractor' 'wt_ext_cli.exe'

$settingsPath = Join-Path $runtime 'settings.json'
if (!$BlenderExe -and (Test-Path -LiteralPath $settingsPath)) {
    $BlenderExe = (Get-Content -LiteralPath $settingsPath -Raw | ConvertFrom-Json).blender
}
if (!$BlenderExe) {
    $command = Get-Command blender.exe -ErrorAction SilentlyContinue
    if ($command) { $BlenderExe = $command.Source }
}
if (!$BlenderExe) {
    Install-Zip 'https://download.blender.org/release/Blender4.5/blender-4.5.0-windows-x64.zip' 'blender-4.5.0-windows-x64.zip' '2ee75e9466d293a784fdf020f60fe1309c1e0610ecf73c64f1fc09b01e5eec56' 'blender-4.5.0-windows-x64' 'blender' 'blender.exe'
    $BlenderExe = Join-Path $runtime 'blender/blender.exe'
}
$BlenderExe = (Resolve-Path -LiteralPath $BlenderExe).Path
$blenderVersion = & $BlenderExe --version | Select-Object -First 1
if ($LASTEXITCODE -ne 0 -or $blenderVersion -notmatch '^Blender (?:4\.[5-9]|[5-9]\.)(?:\.|\d)') { throw 'Select Blender 4.5 LTS or newer.' }
@{blender = $BlenderExe} | ConvertTo-Json | Set-Content -LiteralPath $settingsPath -Encoding utf8
foreach ($path in 'app.py', 'desktop.py', 'blender_setup.py', 'README.md', 'THIRD-PARTY-NOTICES.txt', 'Launch.cmd', 'wtair', 'native') {
    Copy-Item -LiteralPath (Join-Path $sourceRoot $path) -Destination $InstallDir -Recurse -Force
}
& $python (Join-Path $InstallDir 'app.py') doctor
if ($LASTEXITCODE -ne 0) { throw 'The dependency check failed.' }
Write-Host "Ready. Open $(Join-Path $InstallDir 'Launch.cmd')."
