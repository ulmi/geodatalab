# geodatalab installer for Windows (PowerShell).
#
#     irm https://raw.githubusercontent.com/ulmi/geodatalab/main/install.ps1 | iex
#
# What it does, and nothing else (no administrator rights, everything in your user folder):
#   1. installs pixi (https://pixi.sh) if you don't have it, with pixi's own installer;
#   2. gets geodatalab into %USERPROFILE%\geodatalab (a git clone, so it can update itself; if you
#      have no git, pixi installs one for you); if it is already there, it updates it instead;
#   3. installs the manager's environment;
#   4. adds a `gdl` command (%LOCALAPPDATA%\geodatalab\bin\gdl.cmd, put on your PATH) and a
#      "GeoDataLab" entry in the Start menu.
#
# Run it again any time: it updates instead of installing twice.
#
# Uninstall (asks first; your workspace and data folders are never touched):
#     $env:GDL_UNINSTALL=1; irm https://raw.githubusercontent.com/ulmi/geodatalab/main/install.ps1 | iex
#
# Settings (all optional, as environment variables): GDL_DIR, GDL_BIN_DIR, GDL_REPO, GDL_NO_MENU=1,
# GDL_NO_PATH_UPDATE=1, GDL_YES=1 (same meaning as in install.sh).

$ErrorActionPreference = 'Stop'

$Repo   = if ($env:GDL_REPO)    { $env:GDL_REPO }    else { 'https://github.com/ulmi/geodatalab.git' }
$Dir    = if ($env:GDL_DIR)     { $env:GDL_DIR }     else { Join-Path $HOME 'geodatalab' }
$BinDir = if ($env:GDL_BIN_DIR) { $env:GDL_BIN_DIR } else { Join-Path $env:LOCALAPPDATA 'geodatalab\bin' }
$PixiBin = Join-Path $HOME '.pixi\bin'

function Step($n, $text) { Write-Host ""; Write-Host "$n " -NoNewline -ForegroundColor White; Write-Host $text }
function Note($text)     { Write-Host "   $text" }
function Die($text)      { Write-Host ""; Write-Host "geodatalab installer: $text" -ForegroundColor Yellow; exit 1 }

# uninstall: the same checks as install.sh, all before the question
if ($env:GDL_UNINSTALL) {
    Remove-Item Env:GDL_UNINSTALL   # so the next run in this window installs again
    $cmd = Join-Path $BinDir 'gdl.cmd'
    $lnk = Join-Path ([Environment]::GetFolderPath('Programs')) 'GeoDataLab.lnk'
    $ours = (Test-Path $cmd) -and (Select-String -Quiet -SimpleMatch 'Made by install.ps1' $cmd)
    if (-not $env:GDL_DIR -and $ours) {   # the copy the gdl command runs, never some other checkout
        $m = Select-String -Pattern '--manifest-path "(.*)\\pixi\.toml"' $cmd
        if (-not $m) { Die "can't tell where geodatalab is from $cmd. Say it with GDL_DIR." }
        $Dir = $m.Matches[0].Groups[1].Value
    }
    $pixi = (Get-Command pixi -ErrorAction SilentlyContinue).Source
    if (-not $pixi -and (Test-Path (Join-Path $PixiBin 'pixi.exe'))) { $pixi = Join-Path $PixiBin 'pixi.exe' }
    $toml = Join-Path $Dir 'pixi.toml'
    $manager = $false
    $ErrorActionPreference = 'Continue'   # programs may write to stderr; their exit codes are checked
    $env:PYTHONPATH = $Dir
    if (Test-Path $Dir) {
        if (-not ((Test-Path $toml) -and (Test-Path (Join-Path $Dir 'gdl')))) { Die "$Dir doesn't look like geodatalab: not deleting it." }
        if (-not (Test-Path (Join-Path $Dir '.git'))) { Die "$Dir isn't a copy this installer made: delete it by hand." }
        $git = (Get-Command git -ErrorAction SilentlyContinue).Source
        if (-not $git) { $git = Join-Path $PixiBin 'git.exe' }
        if (-not (Test-Path $git)) { Die "no git to check $Dir for files of yours: not deleting it." }
        $files = & $git -C $Dir status --porcelain 2>$null
        if ($LASTEXITCODE -ne 0) { Die "couldn't check $Dir for files of yours: not deleting it." }
        $yours = @($files | Where-Object { $_ -like '[?][?] *' } | ForEach-Object { '     ' + $_.Substring(3) })
        if ($yours.Count) { Die ("these files in $Dir aren't geodatalab's. Move them out first:`n" + ($yours -join "`n")) }
        if ($pixi) {
            & $pixi run --as-is --manifest-path $toml -e default python -c 'from gdl.cleanup import uninstall_main' *> $null
            $manager = $LASTEXITCODE -eq 0
        }
        if (-not $manager -and (Test-Path (Join-Path $Dir 'geodatalab.toml'))) {
            Die "the manager doesn't start, so its workbenches can't be removed safely. Run the installer again, then uninstall."
        }
    }
    Write-Host 'Uninstalling GeoDataLab' -ForegroundColor White
    Note "This removes: $Dir (geodatalab and its settings), every workbench's environment, container image"
    Note 'and service database volume, the gdl command, the Start menu entry and the PATH entry.'
    Note 'It keeps: your workspace and data folders, database folders you chose, pixi.'
    if (-not $env:GDL_YES -and (Read-Host '   Remove GeoDataLab? [y/N]') -notmatch '^(y|yes)$') { Note 'Nothing removed.'; return }
    if ($manager) {
        & $pixi run --as-is --manifest-path $toml -e default python -c 'from gdl.cleanup import uninstall_main; uninstall_main()'
        if ($LASTEXITCODE -ne 0) { Die 'stopped before removing anything else (see above).' }
    }
    if (Test-Path $Dir) {
        cmd /c rmdir /s /q "$Dir"   # rmdir removes folder links, never what they point to
        if (Test-Path $Dir) { Die "couldn't delete all of $Dir (is it open in another window?). Close it and run this again." }
        Note "removed $Dir"
    }
    if ($ours) { Remove-Item $cmd; Note "removed $cmd" }
    if (Test-Path $lnk) { Remove-Item $lnk; Note 'removed the Start menu entry' }
    $userPath = [Environment]::GetEnvironmentVariable('Path', 'User')
    if (($userPath -split ';') -contains $BinDir) {
        [Environment]::SetEnvironmentVariable('Path', (($userPath -split ';' | Where-Object { $_ -ne $BinDir }) -join ';'), 'User')
        Note "removed $BinDir from your PATH"
    }
    Remove-Item Env:PYTHONPATH
    Write-Host 'GeoDataLab is uninstalled.' -ForegroundColor Green
    Note 'pixi stays (other programs may use it).'
    return
}

Write-Host "Installing GeoDataLab into $Dir" -ForegroundColor White

# 1. pixi
Step '(1/4)' 'pixi, the package manager geodatalab runs on'
$pixi = (Get-Command pixi -ErrorAction SilentlyContinue).Source
if (-not $pixi -and (Test-Path (Join-Path $PixiBin 'pixi.exe'))) { $pixi = Join-Path $PixiBin 'pixi.exe' }
if ($pixi) {
    Note "already there: $(& $pixi --version)"
} else {
    Note 'installing it (a single program in .pixi) ...'
    try { Invoke-RestMethod -UseBasicParsing https://pixi.sh/install.ps1 | Invoke-Expression | Out-Null }
    catch { Die "pixi didn't install. Check your internet connection and try again." }
    $pixi = Join-Path $PixiBin 'pixi.exe'
    if (-not (Test-Path $pixi)) { Die "pixi didn't install (no $pixi)." }
    Note "done: $(& $pixi --version)"
}
$env:Path = "$PixiBin;$env:Path"

# git: the updater needs it; pixi brings one along when the system has none
$git = (Get-Command git -ErrorAction SilentlyContinue).Source
if (-not $git) {
    Note 'no git on this computer: pixi installs one for geodatalab ...'
    & $pixi global install git *> $null
    if ($LASTEXITCODE -ne 0) { Die "couldn't install git through pixi." }
    $git = Join-Path $PixiBin 'git.exe'
}

# 2. geodatalab
if (Test-Path (Join-Path $Dir '.git')) {
    Step '(2/4)' 'updating geodatalab'
    & $git -C $Dir pull --ff-only --quiet 2>$null
    if ($LASTEXITCODE -eq 0) { Note 'up to date' } else { Note "couldn't update it (files changed here?): keeping it as it is" }
} elseif ((Test-Path $Dir) -and (Get-ChildItem $Dir -Force | Select-Object -First 1)) {
    Die "$Dir already exists and isn't a geodatalab folder. Move it away, or choose another place with GDL_DIR."
} else {
    Step '(2/4)' 'getting geodatalab'
    & $git clone --quiet $Repo $Dir
    if ($LASTEXITCODE -ne 0) { Die "couldn't download geodatalab. Check your internet connection and try again." }
    Note "in $Dir"
}
if (-not (Test-Path (Join-Path $Dir 'pixi.toml'))) { Die "$Dir has no pixi.toml: is GDL_REPO right?" }

# 3. the manager's environment
Step '(3/4)' 'installing the manager (a minute or two the first time)'
& $pixi install --manifest-path (Join-Path $Dir 'pixi.toml') -e default --quiet *> $null
if ($LASTEXITCODE -ne 0) {
    & $pixi install --manifest-path (Join-Path $Dir 'pixi.toml') -e default
    if ($LASTEXITCODE -ne 0) { Die "the manager's environment didn't install (see the messages above)." }
}
Note 'ready'

# 4. the gdl command and the Start menu entry
Step '(4/4)' 'adding the gdl command and the GeoDataLab app'
New-Item -ItemType Directory -Force -Path $BinDir | Out-Null
$cmd = Join-Path $BinDir 'gdl.cmd'
@"
@echo off
rem geodatalab's manager. Made by install.ps1; run the installer again to refresh it.
set "PATH=$PixiBin;%PATH%"
set "PYTHONPATH=$Dir;%PYTHONPATH%"
"$pixi" run --as-is --manifest-path "$Dir\pixi.toml" -e default python -m gdl %*
"@ | Set-Content -Encoding ASCII $cmd
Note "command: $cmd"

if (-not $env:GDL_NO_MENU) {
    $lnk = Join-Path ([Environment]::GetFolderPath('Programs')) 'GeoDataLab.lnk'
    $shell = New-Object -ComObject WScript.Shell
    $s = $shell.CreateShortcut($lnk)
    $s.TargetPath = $cmd
    $s.WorkingDirectory = $HOME
    $s.Description = 'Make and run geospatial workbenches: JupyterLab, marimo, QGIS, GRASS, PostGIS'
    $s.Save()
    Note 'app: GeoDataLab in the Start menu'
}

if (-not $env:GDL_NO_PATH_UPDATE) {
    $userPath = [Environment]::GetEnvironmentVariable('Path', 'User')
    if (-not (($userPath -split ';') -contains $BinDir)) {
        [Environment]::SetEnvironmentVariable('Path', ($(if ($userPath) { "$userPath;" } else { '' }) + $BinDir), 'User')
        Note "added $BinDir to your PATH (new terminals)"
    }
}

Write-Host ""
Write-Host 'GeoDataLab is installed.' -ForegroundColor Green
if (-not $env:GDL_NO_MENU) { Note 'Open it: GeoDataLab in the Start menu, or type  gdl  in a new terminal.' }
else { Note 'Open it: type  gdl  in a new terminal.' }
Note 'Update it later from inside (GDL Tools), or run this installer again.'
