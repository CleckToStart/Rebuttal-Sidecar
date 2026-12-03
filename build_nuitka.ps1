param(
    [switch]$OneFile,
    [switch]$Installer,
    [switch]$InstallerOnly,
    [switch]$RegisterContextMenu,
    [switch]$UnregisterContextMenu
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$PythonExe = Join-Path $RepoRoot ".venv\Scripts\python.exe"
$DistDir = Join-Path $RepoRoot "dist"
$StandaloneDir = Join-Path $DistDir "RebuttalSidecar"
$StandaloneExe = Join-Path $StandaloneDir "RebuttalSidecar.exe"
$OneFileExe = Join-Path $DistDir "RebuttalSidecar.exe"

if ($RegisterContextMenu) {
    $TargetExe = if ($OneFile) { $OneFileExe } elseif (Test-Path $StandaloneExe) { $StandaloneExe } else { $OneFileExe }
    if (-not (Test-Path $TargetExe)) {
        Write-Error "Compiled binary not found at $TargetExe. Run build_nuitka.ps1 first."
    }
    $regKey = "HKCU:\Software\Classes\Directory\shell\RebuttalSidecar"
    New-Item -Path $regKey -Force | Out-Null
    Set-ItemProperty -Path $regKey -Name "(Default)" -Value "用 Rebuttal Sidecar 打开"
    Set-ItemProperty -Path $regKey -Name "Icon" -Value "$TargetExe,0"
    New-Item -Path "$regKey\command" -Force | Out-Null
    Set-ItemProperty -Path "$regKey\command" -Name "(Default)" -Value "`"$TargetExe`" `"%1`""
    Write-Host "Registered Explorer context menu under HKCU -> $TargetExe"
    exit 0
}

if ($UnregisterContextMenu) {
    Remove-Item -Path "HKCU:\Software\Classes\Directory\shell\RebuttalSidecar" -Recurse -Force -ErrorAction SilentlyContinue
    Write-Host "Removed Explorer context menu."
    exit 0
}

function Get-ProjectVersion {
    $pyproject = Join-Path $RepoRoot "pyproject.toml"
    if (Test-Path $pyproject) {
        $match = Select-String -Path $pyproject -Pattern '^\s*version\s*=\s*"([^"]+)"' | Select-Object -First 1
        if ($match) {
            return $match.Matches[0].Groups[1].Value
        }
    }
    return "1.1.0"
}

function Find-IsccExe {
    $cmd = Get-Command iscc -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    $cands = @(
        "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
        "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
        "$env:ProgramFiles\Inno Setup 6\ISCC.exe"
    )
    return ($cands | Where-Object { Test-Path $_ } | Select-Object -First 1)
}

if (-not $InstallerOnly) {
    if (-not (Test-Path $PythonExe)) {
        Write-Error ".venv not found. Create .venv and install dependencies first."
    }

    $IconScript = Join-Path $RepoRoot "scripts\generate_icon.py"
    $IconPath = Join-Path $RepoRoot "assets\icon.ico"
    if (-not (Test-Path $IconPath)) {
        & $PythonExe $IconScript
    }

    # Detect MSVC first; fall back to MinGW64 when Visual Studio Build Tools are absent.
    $compilerArgs = @("--mingw64", "--assume-yes-for-downloads")
    $vswhere = "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer\vswhere.exe"
    if ((Get-Command cl -ErrorAction SilentlyContinue) -or ((Test-Path $vswhere) -and (& $vswhere -latest -products * -property installationPath))) {
        $compilerArgs = @("--msvc=latest")
    }

    $SrcDir = Join-Path $RepoRoot "src"
    $MainPy = Join-Path $SrcDir "main.py"
    $WebDir = Join-Path $RepoRoot "web"
    $SkillsDir = Join-Path $RepoRoot "skills"
    $env:PYTHONPATH = $SrcDir

    $modeArgs = @("--standalone")
    $StandaloneLocked = $false
    $InstallerSourceDir = $StandaloneDir
    if ($OneFile) {
        $modeArgs += "--onefile"
        Write-Host "Building RebuttalSidecar.exe (onefile portable) with Nuitka ($($compilerArgs[0]))..."
    } else {
        $StandaloneLocked = [bool](Get-Process RebuttalSidecar -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $StandaloneExe })
        if ($StandaloneLocked) {
            Write-Host "Notice: $StandaloneExe is currently running; building installer from staging dist\main.dist without touching the running directory."
        } elseif (Test-Path $StandaloneDir) {
            Remove-Item -Path $StandaloneDir -Recurse -Force
        }
        $MainDist = Join-Path $DistDir "main.dist"
        if (Test-Path $MainDist) {
            Remove-Item -Path $MainDist -Recurse -Force
        }
        Write-Host "Building RebuttalSidecar (fast standalone DLL directory) with Nuitka ($($compilerArgs[0]))..."
    }

    & $PythonExe -m nuitka `
        @modeArgs `
        @compilerArgs `
        --windows-console-mode=disable `
        --windows-icon-from-ico="$IconPath" `
        --include-package=webview.platforms.winforms `
        --include-package=webview.platforms.edgechromium `
        --include-package=pythonnet `
        --include-package=clr_loader `
        --include-module=clr `
        --include-package-data=webview `
        --include-data-dir="$WebDir=web" `
        --include-data-dir="$SkillsDir=skills" `
        --include-data-files="$IconPath=assets/icon.ico" `
        --nofollow-import-to=pytest,unittest,tkinter,_tkinter,PIL,numpy,pydoc,pdb,doctest `
        --remove-output `
        --output-dir="$DistDir" `
        --output-filename=RebuttalSidecar.exe `
        "$MainPy"

    if ($LASTEXITCODE -ne 0) {
        exit $LASTEXITCODE
    }

    if (-not $OneFile) {
        $MainDist = Join-Path $DistDir "main.dist"
        if (Test-Path $MainDist) {
            if ($StandaloneLocked) {
                $InstallerSourceDir = $MainDist
                Write-Host "Staged fresh Nuitka build at $MainDist (kept running $StandaloneDir untouched)."
            } else {
                Move-Item -Path $MainDist -Destination $StandaloneDir
                $InstallerSourceDir = $StandaloneDir
                Write-Host "Built Nuitka standalone DLL release: $StandaloneExe"
            }
        } else {
            Write-Host "Built Nuitka standalone DLL release: $StandaloneExe"
        }
    } else {
        Write-Host "Built Nuitka onefile release binary: $OneFileExe"
    }
}

if ($Installer -or $InstallerOnly) {
    if ($InstallerOnly) {
        $InstallerSourceDir = $StandaloneDir
    }
    $TargetInstallerExe = Join-Path $InstallerSourceDir "RebuttalSidecar.exe"
    if (-not (Test-Path $TargetInstallerExe)) {
        Write-Error "Standalone directory not found at $InstallerSourceDir. Build standalone first (without -OneFile)."
    }
    $IsccExe = Find-IsccExe
    if (-not $IsccExe) {
        Write-Error "Inno Setup 6 (ISCC.exe) not found. Install via: winget install -e --id JRSoftware.InnoSetup"
    }
    $IssPath = Join-Path $RepoRoot "installer\RebuttalSidecar.iss"
    $Version = Get-ProjectVersion
    Write-Host "Compiling Windows Installer Setup-$Version via ISCC from $InstallerSourceDir..."
    & $IsccExe "/DAppVersion=$Version" "/DSourceDir=$InstallerSourceDir" "$IssPath"
    if ($LASTEXITCODE -ne 0) {
        exit $LASTEXITCODE
    }
    if (-not $InstallerOnly -and $StandaloneLocked -and (Test-Path (Join-Path $DistDir "main.dist"))) {
        Remove-Item -Path (Join-Path $DistDir "main.dist") -Recurse -Force -ErrorAction SilentlyContinue
    }
    $SetupExe = Join-Path $DistDir "RebuttalSidecar-Setup-$Version.exe"
    Write-Host "Built Windows Installer: $SetupExe"
}
