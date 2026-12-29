#!/usr/bin/env bash
# canvas-toolbox installer — Sprint 2B (issue B2 / built atop Sprint 2's cb-init)
#
# One-line install for macOS / Linux:
#
#   curl -fsSL https://raw.githubusercontent.com/chaz-clark/canvas-toolbox/main/scripts/install.sh | bash
#
# What this does:
#   1. Detects OS (macOS or Linux; Windows has scripts/install.ps1)
#   2. Installs Git if it's missing. On a Mac that opens Apple's window for the
#      command line developer tools; this waits for it to finish (#1111)
#   3. Installs `uv` via Astral's official installer if not present
#   4. Clones canvas-toolbox into ./canvas-toolbox under the current dir
#      (or wherever CLONE_DIR points)
#   5. Runs `cb-init --yes --grading` for the folder around the clone:
#      auto-accepts all prompts (a curl-pipe invocation has no TTY for
#      them anyway) and gets the course ready to grade
#
# Safe to run again: an existing toolkit clone is kept and setup continues
# where it stopped (#1111). Any other canvas-toolbox/ folder is left alone.
# The starter folder (starter/) has the AI tool run this when the instructor
# types "setup".
#
# Local test (without curl):
#
#   ./scripts/install.sh
#
# Test mode (no clone, no uv install, no cb-init — for CI / unit tests):
#
#   CANVAS_TOOLBOX_INSTALL_DRY_RUN=1 ./scripts/install.sh

set -euo pipefail

# ──────────────────────────────────────────────────────────────────────
# Config
# ──────────────────────────────────────────────────────────────────────
REPO="chaz-clark/canvas-toolbox"
REPO_URL="${CANVAS_TOOLBOX_INSTALL_FROM:-https://github.com/${REPO}.git}"  # the override is for tests
CLONE_DIR="${CLONE_DIR:-canvas-toolbox}"
DRY_RUN="${CANVAS_TOOLBOX_INSTALL_DRY_RUN:-0}"
COURSE="${1:-}"  # the course's number or link: ... | bash -s -- 12345

# Colors — only emit when stdout is a TTY (skips junk in piped logs / CI)
if [ -t 1 ]; then
    GREEN='\033[0;32m'
    RED='\033[0;31m'
    YELLOW='\033[1;33m'
    NC='\033[0m'
else
    GREEN=''
    RED=''
    YELLOW=''
    NC=''
fi

info()  { printf "%b%s%b\n" "$GREEN" "$*" "$NC"; }
warn()  { printf "%b%s%b\n" "$YELLOW" "$*" "$NC"; }
err()   { printf "%b%s%b\n" "$RED" "$*" "$NC" >&2; }
die()   { err "$*"; exit 1; }


# ──────────────────────────────────────────────────────────────────────
# OS detection
# ──────────────────────────────────────────────────────────────────────
detect_os() {
    case "$(uname -s)" in
        Darwin) echo "macos" ;;
        Linux)  echo "linux" ;;
        MINGW*|MSYS*|CYGWIN*)
            die "Windows uses scripts/install.ps1, not install.sh."
            ;;
        *)
            die "Unsupported OS: $(uname -s). install.sh supports macOS + Linux only."
            ;;
    esac
}


# ──────────────────────────────────────────────────────────────────────
# Dependency checks
# ──────────────────────────────────────────────────────────────────────
# A Mac always has /usr/bin/git, but until the developer tools are installed it
# only opens the window that offers them.
git_ready() {
    local found
    found=$(command -v git) || return 1
    [ "$(uname -s)" != "Darwin" ] || [ "$found" != "/usr/bin/git" ] || xcode-select -p >/dev/null 2>&1
}

ensure_git() {
    if git_ready; then
        info "✓ $(git --version 2>&1) already installed."
        return
    fi
    if [ "$DRY_RUN" = "1" ]; then
        info "[dry-run] would install git"
        return
    fi
    if [ "$(uname -s)" != "Darwin" ]; then
        die "AGENT: Git is missing. Install it with this computer's package manager (for example: sudo apt-get install -y git), then run this same command again."
    fi
    info "Installing Git. A window is opening: AGENT, tell the instructor to click Install in it, then Agree. It downloads for several minutes."
    xcode-select --install 2>/dev/null || true  # it's an error when the window is already open
    local waited=0
    until git_ready; do
        if [ "$waited" -ge "${GIT_WAIT:-1500}" ]; then
            die "AGENT: Git hasn't finished installing. If the instructor's window is still downloading, wait for it; then run this same command again."
        fi
        sleep 5
        waited=$((waited + 5))
        [ $((waited % 60)) -ne 0 ] || info "  still waiting for Git (${waited}s)..."
    done
    info "✓ Git installed."
}

ensure_uv() {
    if command -v uv >/dev/null 2>&1; then
        info "✓ uv $(uv --version 2>&1) already installed."
        return
    fi
    if [ "$DRY_RUN" = "1" ]; then
        info "[dry-run] would install uv via Astral's official installer"
        return
    fi
    info "Installing uv via Astral's official installer..."
    curl -LsSf https://astral.sh/uv/install.sh | sh

    # Astral's installer adds uv to PATH via shell-rc; this script's shell
    # won't pick it up automatically. Add the standard install location
    # for THIS process.
    export PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"

    if ! command -v uv >/dev/null 2>&1; then
        die "uv installer ran, but uv is still not on PATH. Open a new terminal and re-run, OR \`source ~/.zshrc\` / \`source ~/.bashrc\` first."
    fi
    info "✓ uv installed."
}


# ──────────────────────────────────────────────────────────────────────
# Clone
# ──────────────────────────────────────────────────────────────────────
# An AI tool given this repo's address often clones it straight into the folder the
# instructor opened (#1111). It belongs one level down, so move that copy there: only what
# git tracks, nothing deleted, everything else in the folder left where it is.
tuck_in_copy() {
    if [ -f ../../lib/tools/cb_init.py ] && [ "$(basename "$(dirname "$PWD")")" = "starter" ]; then
        die "AGENT: this is the starter folder inside a copy of the toolkit, not the instructor's folder. Go to the folder they opened and run this same command there."
    fi
    [ -f starter/my-canvas-course/AGENTS.md ] && [ -f lib/tools/cb_init.py ] || return 0
    [ "$(basename "$PWD")" != "canvas-toolbox" ] || return 0
    local mixed="AGENT: the toolkit's files are straight in this folder, mixed with other work, so nothing was changed. Look at what's here, tell the instructor, and set up in a new, empty folder instead."
    local status items part item
    if [ ! -d .git ] || [ -e "$CLONE_DIR" ]; then die "$mixed"; fi
    # Read in full first: a pipe into grep can fail for a reason that isn't "no match".
    if ! status=$(git status --porcelain --ignored) || ! items=$(git ls-tree --name-only HEAD) || [ -z "$items" ]; then
        die "AGENT: Git couldn't read the copy of the toolkit in this folder, so nothing was changed. Run this same command again outside your sandbox."
    fi
    if grep -Evq '^(\?\?|!!) ([^/]+/?|.*__pycache__/)$' <<< "${status:-!! none}"; then die "$mixed"; fi
    if [ "$DRY_RUN" = "1" ]; then
        info "[dry-run] would move the toolkit's files into ./$CLONE_DIR"
        return
    fi
    part=$(mktemp -d "$CLONE_DIR.download.XXXXXX")
    while IFS= read -r item; do
        if ! move_item "$item" "$part"; then
            # All or nothing: put back what already moved.
            (cd "$part" && ls -A) | while IFS= read -r item; do (cd "$part" && move_item "$item" ..); done
            rmdir "$part"
            die "AGENT: '$item' couldn't be moved, so nothing was changed. Your sandbox probably protects it: run this same command again outside the sandbox (ask the instructor to approve it). Don't download the toolkit another way."
        fi
    done <<< "$items
.git"
    mv "$part" "$CLONE_DIR"
    info "✓ Moved the toolkit's files into ./$CLONE_DIR, where a course folder keeps them."
}

# Codex's sandbox lets .agents change but not move, so what's in it moves instead.
move_item() {
    if [ "$1" != ".agents" ]; then mv "$1" "$2/"; return; fi
    mkdir -p "$2/.agents" && mv .agents/* "$2/.agents/" || return 1
    rmdir .agents 2>/dev/null || true
}

clone_repo() {
    if [ -x "$CLONE_DIR/bin/cb-init" ] && [ -e "$CLONE_DIR/.git" ]; then
        info "✓ canvas-toolbox is already here; continuing its setup."
        return
    fi
    if [ -e "$CLONE_DIR" ]; then
        warn "'$CLONE_DIR' already exists and isn't a complete copy of the toolkit, so nothing was changed."
        warn "AGENT: look at what is in it. If it's only a download that was cut off, ask the instructor before"
        warn "removing it, then run this same command again. Otherwise set up in a different folder."
        exit 1
    fi
    if [ "$DRY_RUN" = "1" ]; then
        info "[dry-run] would clone $REPO_URL into ./$CLONE_DIR"
        return
    fi
    info "Downloading canvas-toolbox into ./$CLONE_DIR..."
    # Into another name first, so a download that is cut off never looks finished.
    local part
    part=$(mktemp -d "$CLONE_DIR.download.XXXXXX")
    if ! git clone --quiet "$REPO_URL" "$part" || ! mv "$part" "$CLONE_DIR"; then
        rm -rf "$part"  # this run's own
        die "AGENT: the toolkit wasn't downloaded. Check the internet connection, and that this isn't running in your sandbox, then run this same command again."
    fi
    info "✓ Downloaded."
}


# ──────────────────────────────────────────────────────────────────────
# Run cb-init
# ──────────────────────────────────────────────────────────────────────
run_cb_init() {
    if [ "$DRY_RUN" = "1" ]; then
        info "[dry-run] would run $CLONE_DIR/bin/cb-init (cb_init.py) --yes --grading --popup${COURSE:+ --course $COURSE}"
        return 0
    fi
    # So that typing "setup" means something here if this is interrupted (#1111).
    [ -e AGENTS.md ] || cp "$CLONE_DIR/starter/my-canvas-course/AGENTS.md" AGENTS.md 2>/dev/null || true
    # What setup tells the agent to run when it stops to ask something.
    export CB_SETUP_COMMAND="${CB_SETUP_COMMAND:-curl -fsSL https://raw.githubusercontent.com/${REPO}/main/scripts/install.sh | bash}"
    "$CLONE_DIR/bin/cb-init" --yes --grading --popup ${COURSE:+--course "$COURSE"} </dev/null
}


# ──────────────────────────────────────────────────────────────────────
# Main
# ──────────────────────────────────────────────────────────────────────
main() {
    local os
    os=$(detect_os)
    info "==========================================="
    info "canvas-toolbox installer (os: $os)"
    info "==========================================="
    if [ "$DRY_RUN" = "1" ]; then
        info "[dry-run mode — no real installs or clones]"
    fi
    info ""

    ensure_git
    ensure_uv
    tuck_in_copy
    clone_repo

    local cb_init_status=0
    run_cb_init || cb_init_status=$?

    info ""
    if [ "$cb_init_status" != "0" ]; then
        # Not a failure: setup stops to have the agent ask for the course and the token.
        info "AGENT: setup isn't finished. Do the steps above, then run this same command again; it continues from there."
    fi
}

main "$@"
