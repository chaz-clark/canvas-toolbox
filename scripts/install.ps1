# canvas-toolbox installer for Windows (PowerShell) — Sprint top-stars-sweep v0.57.0
#
# One-line install:
#
#   irm https://raw.githubusercontent.com/chaz-clark/canvas-toolbox/main/scripts/install.ps1 | iex
#
# Mirrors scripts/install.sh for the macOS/Linux side. What this does:
#   1. Installs Git if it's missing: winget first, then Git's own installer
#      for this user only, which needs no administrator (#1111)
#   2. Installs uv via Astral's official PowerShell installer if missing
#   3. Clones canvas-toolbox into .\canvas-toolbox under the current dir
#      (override via $env:CLONE_DIR)
#   4. Runs `cb-init --yes --grading` for the folder around the clone:
#      auto-accepts all prompts and gets the course ready to grade
#
# Safe to run again: an existing toolkit clone is kept and setup continues
# where it stopped (#1111). Any other canvas-toolbox\ folder is left alone.
#
# Test mode (no clone, no uv install, no cb-init — for dry-run validation):
#
#   $env:CANVAS_TOOLBOX_INSTALL_DRY_RUN = "1"; .\scripts\install.ps1

$ErrorActionPreference = "Stop"

# Config
$Repo = "chaz-clark/canvas-toolbox"
# The override is for tests.
$RepoUrl = if ($env:CANVAS_TOOLBOX_INSTALL_FROM) { $env:CANVAS_TOOLBOX_INSTALL_FROM } else { "https://github.com/$Repo.git" }
$CloneDir = if ($env:CLONE_DIR) { $env:CLONE_DIR } else { "canvas-toolbox" }
# The course's number or link: Set-Item env:CB_COURSE 12345; irm ... | iex
$courseFlags = @(if ($env:CB_COURSE) { "--course", $env:CB_COURSE })
$DryRun = $env:CANVAS_TOOLBOX_INSTALL_DRY_RUN -eq "1"

function Info($msg)  { Write-Host $msg -ForegroundColor Green }
function Warn($msg)  { Write-Host $msg -ForegroundColor Yellow }
function Die($msg)   { Write-Host $msg -ForegroundColor Red; exit 1 }


# --- Dependency checks ---

# A program installed just now isn't on this window's PATH yet.
function Add-GitToPath {
    $env:Path = "$env:Path;$env:ProgramFiles\Git\cmd;$env:LOCALAPPDATA\Programs\Git\cmd"
}

function Ensure-Git {
    Add-GitToPath
    if (Get-Command git -ErrorAction SilentlyContinue) {
        Info "✓ $(git --version) already installed."
        return
    }
    if ($DryRun) {
        Info "[dry-run] would install git"
        return
    }
    Info "Installing Git. If Windows asks to let it make changes: AGENT, tell the instructor to click Yes."
    if (Get-Command winget -ErrorAction SilentlyContinue) {
        winget install --id Git.Git -e --source winget --silent --accept-package-agreements --accept-source-agreements | Out-Host
    }
    if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
        Info "Downloading Git's own installer..."
        try {
            $release = Invoke-RestMethod "https://api.github.com/repos/git-for-windows/git/releases/latest"
            $asset = $release.assets | Where-Object { $_.name -match '^Git-[\d.]+-64-bit\.exe$' } | Select-Object -First 1
            $installer = Join-Path $env:TEMP $asset.name
            $ProgressPreference = "SilentlyContinue"
            Invoke-WebRequest $asset.browser_download_url -OutFile $installer -UseBasicParsing
            Start-Process $installer -ArgumentList "/VERYSILENT", "/NORESTART", "/CURRENTUSER" -Wait
            Remove-Item $installer -ErrorAction SilentlyContinue
        } catch { Die "AGENT: Git couldn't be downloaded ($_). Check the internet connection, then run this same command again." }
    }
    if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
        Die "AGENT: Git didn't install. If a Windows prompt was refused or missed, run this same command again."
    }
    Info "✓ Git installed."
}

function Ensure-Uv {
    $uv = Get-Command uv -ErrorAction SilentlyContinue
    if ($uv) {
        $version = (uv --version)
        Info "✓ $version already installed."
        return
    }
    if ($DryRun) {
        Info "[dry-run] would install uv via Astral's official installer"
        return
    }
    Info "Installing uv via Astral's official installer..."
    irm https://astral.sh/uv/install.ps1 | iex

    # Astral's installer updates PATH via the registry, but this session
    # doesn't pick it up automatically. Add the standard install location
    # to PATH for this process.
    $env:Path = "$env:USERPROFILE\.local\bin;$env:Path"

    $uv = Get-Command uv -ErrorAction SilentlyContinue
    if (-not $uv) {
        Die "uv installer ran, but uv is still not on PATH. Open a new PowerShell session and re-run."
    }
    Info "✓ uv installed."
}


# --- Clone ---

# An AI tool given this repo's address often clones it straight into the folder the
# instructor opened (#1111). It belongs one level down, so move that copy there: only what
# git tracks, nothing deleted, everything else in the folder left where it is.
function Move-CopyIn {
    if ((Test-Path "..\..\lib\tools\cb_init.py") -and ((Split-Path -Leaf (Split-Path (Get-Location))) -eq "starter")) {
        Die "AGENT: this is the starter folder inside a copy of the toolkit, not the instructor's folder. Go to the folder they opened and run this same command there."
    }
    if (-not ((Test-Path "starter\my-canvas-course\AGENTS.md") -and (Test-Path "lib\tools\cb_init.py"))) { return }
    if ((Split-Path -Leaf (Get-Location)) -eq "canvas-toolbox") { return }
    $mixed = "AGENT: the toolkit's files are straight in this folder, mixed with other work, so nothing was changed. Look at what's here, tell the instructor, and set up in a new, empty folder instead."
    if ((-not (Test-Path .git -PathType Container)) -or (Test-Path $CloneDir)) { Die $mixed }
    $status = @(git status --porcelain --ignored)
    $read = $LASTEXITCODE -eq 0
    $items = @(git ls-tree --name-only HEAD)
    if (-not $read -or $LASTEXITCODE -ne 0 -or $items.Count -eq 0) {
        Die "AGENT: Git couldn't read the copy of the toolkit in this folder, so nothing was changed. Run this same command again outside your sandbox."
    }
    if (@($status | Where-Object { $_ -notmatch '^(\?\?|!!) ([^/]+/?|.*__pycache__/)$' }).Count -gt 0) { Die $mixed }
    if ($DryRun) {
        Info "[dry-run] would move the toolkit's files into .\$CloneDir"
        return
    }
    $part = "$CloneDir.download.$([guid]::NewGuid().ToString('N').Substring(0, 6))"
    New-Item -ItemType Directory $part | Out-Null
    foreach ($item in $items + ".git") {
        try { Move-Item -LiteralPath $item $part -Force }
        catch {
            # All or nothing: put back what already moved.
            Get-ChildItem -Force $part | ForEach-Object { Move-Item -LiteralPath $_.FullName . -Force }
            Remove-Item $part
            Die "AGENT: '$item' couldn't be moved ($_), so nothing was changed. Close anything using this folder's files, then run this same command again outside your sandbox (ask the instructor to approve it). Don't download the toolkit another way."
        }
    }
    Move-Item $part $CloneDir
    Info "✓ Moved the toolkit's files into .\$CloneDir, where a course folder keeps them."
}

function Clone-Repo {
    if ((Test-Path "$CloneDir\bin\cb-init.cmd") -and (Test-Path "$CloneDir\.git")) {
        Info "✓ canvas-toolbox is already here; continuing its setup."
        return
    }
    if (Test-Path $CloneDir) {
        Warn "'$CloneDir' already exists and isn't a complete copy of the toolkit, so nothing was changed."
        Warn "AGENT: look at what is in it. If it's only a download that was cut off, ask the instructor before"
        Warn "removing it, then run this same command again. Otherwise set up in a different folder."
        exit 1
    }
    if ($DryRun) {
        Info "[dry-run] would clone $RepoUrl into .\$CloneDir"
        return
    }
    Info "Downloading canvas-toolbox into .\$CloneDir..."
    # Into another name first, so a download that is cut off never looks finished.
    $part = "$CloneDir.download.$([guid]::NewGuid().ToString('N').Substring(0, 6))"
    git clone --quiet $RepoUrl $part
    if ($LASTEXITCODE -ne 0) { Die "AGENT: the toolkit wasn't downloaded. Check the internet connection, then run this same command again." }
    try { Move-Item $part $CloneDir }
    catch { Die "AGENT: Windows didn't let the downloaded folder '$part' be renamed to '$CloneDir' ($_). If this folder is in OneDrive, set up in a folder outside it; otherwise run this same command again." }
    Info "✓ Downloaded."
}


# --- Main ---

Info "==========================================="
Info "canvas-toolbox installer (os: windows)"
Info "==========================================="
if ($DryRun) { Info "[dry-run mode - no real installs or clones]" }
Info ""

Ensure-Git
Ensure-Uv
Move-CopyIn
Clone-Repo

if ($DryRun) {
    Info "[dry-run] would run $CloneDir\bin\cb-init.cmd (cb_init.py) --yes --grading --popup $courseFlags"
} else {
    # So that typing "setup" means something here if this is interrupted (#1111).
    $starter = Join-Path $CloneDir "starter\my-canvas-course\AGENTS.md"
    if (-not (Test-Path AGENTS.md) -and (Test-Path $starter)) { Copy-Item $starter AGENTS.md }
    # What setup tells the agent to run when it stops to ask something.
    $env:CB_SETUP_COMMAND = "powershell -NoProfile -ExecutionPolicy Bypass -Command `"irm https://raw.githubusercontent.com/$Repo/main/scripts/install.ps1 | iex`""
    $null | & (Join-Path (Resolve-Path $CloneDir) "bin\cb-init.cmd") --yes --grading --popup @courseFlags
    if ($LASTEXITCODE -ne 0) {
        # Not a failure: setup stops to have the agent ask for the course and the token.
        Info ""
        Info "AGENT: setup isn't finished. Do the steps above, then run this same command again; it continues from there."
    }
}
