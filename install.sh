#!/usr/bin/env bash
# One-line GitHub installer and local source installer for TankOpenCode.
#
# Remote example:
#   curl -fsSL https://raw.githubusercontent.com/OWNER/REPO/main/install.sh \
#     | sudo bash -s -- --repository https://github.com/OWNER/REPO
#
# Local example:
#   sudo ./install.sh
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" 2>/dev/null && pwd || true)"
REPOSITORY="${TANKOPENCODE_REPOSITORY:-}"
REF="${TANKOPENCODE_REF:-main}"
PREFIX="${PREFIX:-/usr/local}"
DESTDIR="${DESTDIR:-}"
USER_INSTALL=0
UNINSTALL=0

usage() {
    cat <<'USAGE'
TankOpenCode installer

Usage:
  ./install.sh
  ./install.sh --user
  ./install.sh --repository https://github.com/OWNER/REPOSITORY

Remote one-line install:
  curl -fsSL https://raw.githubusercontent.com/OWNER/REPO/main/install.sh | \
    sudo bash -s -- --repository https://github.com/OWNER/REPO

Options:
  --repository URL   GitHub repository URL when this script is piped to bash
  --ref REF          Git branch or tag to install (default: main)
  --prefix DIR       Install prefix (default: /usr/local)
  --user             Install to ~/.local without sudo
  --destdir DIR      Package staging root
  --uninstall        Remove an existing local installation
  -h, --help         Show this help
USAGE
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --repository|--repo)
            [[ $# -ge 2 ]] || { echo "error: --repository needs a URL" >&2; exit 2; }
            REPOSITORY="$2"; shift 2 ;;
        --repository=*|--repo=*)
            REPOSITORY="${1#*=}"; shift ;;
        --ref)
            [[ $# -ge 2 ]] || { echo "error: --ref needs a branch or tag" >&2; exit 2; }
            REF="$2"; shift 2 ;;
        --ref=*) REF="${1#*=}"; shift ;;
        --prefix)
            [[ $# -ge 2 ]] || { echo "error: --prefix needs a directory" >&2; exit 2; }
            PREFIX="$2"; shift 2 ;;
        --prefix=*) PREFIX="${1#*=}"; shift ;;
        --user) USER_INSTALL=1; shift ;;
        --destdir)
            [[ $# -ge 2 ]] || { echo "error: --destdir needs a directory" >&2; exit 2; }
            DESTDIR="$2"; shift 2 ;;
        --destdir=*) DESTDIR="${1#*=}"; shift ;;
        --uninstall) UNINSTALL=1; shift ;;
        -h|--help) usage; exit 0 ;;
        *) echo "error: unknown option: $1" >&2; usage >&2; exit 2 ;;
    esac
done

PREFIX="${PREFIX/#\~/$HOME}"
DESTDIR="${DESTDIR%/}"
if [[ "$USER_INSTALL" -eq 1 ]]; then
    PREFIX="$HOME/.local"
fi
if [[ -z "$PREFIX" || "$PREFIX" != /* ]]; then
    echo "error: --prefix must be an absolute path" >&2
    exit 2
fi
if [[ "$UNINSTALL" -eq 1 ]]; then
    rm -f "$DESTDIR$PREFIX/bin/tankopencode"
    rm -rf "$DESTDIR$PREFIX/lib/tankopencode"
    rm -rf "$DESTDIR$PREFIX/share/doc/tankopencode"
    rm -f "$DESTDIR$PREFIX/share/man/man1/tankopencode.1.gz"
    rm -f "$DESTDIR$PREFIX/share/bash-completion/completions/tankopencode"
    rm -f "$DESTDIR$PREFIX/share/applications/tankopencode.desktop"
    echo "Uninstalled TankOpenCode from $PREFIX; user settings and logs were kept."
    exit 0
fi

# If this is a checkout or extracted archive, use the local source directly.
if [[ -f "$SCRIPT_DIR/packaging/install.sh" && -d "$SCRIPT_DIR/lib/tankopencode" ]]; then
    exec "$SCRIPT_DIR/packaging/install.sh" --prefix "$PREFIX" --destdir "$DESTDIR"
fi

if [[ -z "$REPOSITORY" ]]; then
    echo "error: this script was piped to bash, so it needs --repository URL." >&2
    echo "       Example: --repository https://github.com/OWNER/REPO" >&2
    exit 2
fi

if ! command -v curl >/dev/null 2>&1 && ! command -v wget >/dev/null 2>&1; then
    echo "error: curl or wget is required to download TankOpenCode." >&2
    exit 1
fi
if ! command -v tar >/dev/null 2>&1; then
    echo "error: tar is required to extract TankOpenCode." >&2
    exit 1
fi

REPOSITORY="${REPOSITORY%.git}"
if [[ "$REPOSITORY" == *.tar.gz ]]; then
    ARCHIVE_URL="$REPOSITORY"
else
    ARCHIVE_URL="${REPOSITORY%/}/archive/refs/heads/${REF}.tar.gz"
fi

TEMP_DIR="$(mktemp -d "${TMPDIR:-/tmp}/tankopencode-install.XXXXXX")"
trap 'rm -rf "$TEMP_DIR"' EXIT
ARCHIVE="$TEMP_DIR/source.tar.gz"

echo "Downloading TankOpenCode from $REPOSITORY ($REF)..." >&2
if command -v curl >/dev/null 2>&1; then
    curl -fL --retry 3 --connect-timeout 15 "$ARCHIVE_URL" -o "$ARCHIVE"
else
    wget -O "$ARCHIVE" "$ARCHIVE_URL"
fi

tar -xzf "$ARCHIVE" -C "$TEMP_DIR"
SOURCE_DIR="$(find "$TEMP_DIR" -mindepth 1 -maxdepth 1 -type d -print -quit)"
if [[ -z "$SOURCE_DIR" || ! -f "$SOURCE_DIR/packaging/install.sh" ]]; then
    echo "error: downloaded archive does not contain a TankOpenCode source tree." >&2
    exit 1
fi

exec "$SOURCE_DIR/packaging/install.sh" --prefix "$PREFIX" --destdir "$DESTDIR"
