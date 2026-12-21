#!/usr/bin/env bash
# Install or uninstall TankOpenCode without a package manager.
#
# Works from a source checkout (packaging/install.sh) and from the root of an
# unpacked release tarball (install.sh).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

PREFIX="${PREFIX:-/usr/local}"
DESTDIR="${DESTDIR:-}"
UNINSTALL=0

usage() {
    cat <<EOF
Usage: $0 [OPTIONS]

Install TankOpenCode under PREFIX (default: /usr/local).

Options:
  --prefix DIR    installation prefix (default: /usr/local)
  --destdir DIR   staging root for packaging (default: empty)
  --uninstall     remove installed files (user config/state are kept)
  -h, --help      show this help

Examples:
  sudo $0
  $0 --prefix "\$HOME/.local"
  sudo $0 --uninstall
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --prefix)
            [[ $# -ge 2 ]] || { echo "error: --prefix needs a value" >&2; exit 2; }
            PREFIX="$2"; shift 2 ;;
        --prefix=*)
            PREFIX="${1#--prefix=}"; shift ;;
        --destdir)
            [[ $# -ge 2 ]] || { echo "error: --destdir needs a value" >&2; exit 2; }
            DESTDIR="$2"; shift 2 ;;
        --destdir=*)
            DESTDIR="${1#--destdir=}"; shift ;;
        --uninstall)
            UNINSTALL=1; shift ;;
        -h|--help)
            usage; exit 0 ;;
        *)
            echo "error: unknown option: $1" >&2
            usage >&2
            exit 2 ;;
    esac
done

PREFIX="${PREFIX/#\~/$HOME}"
if [[ -z "$PREFIX" || "$PREFIX" != /* ]]; then
    echo "error: --prefix must be an absolute path" >&2
    exit 2
fi
PREFIX="${PREFIX%/}"
DESTDIR="${DESTDIR%/}"

BINDIR="$DESTDIR$PREFIX/bin"
LIBDIR="$DESTDIR$PREFIX/lib/tankopencode"
DOCDIR="$DESTDIR$PREFIX/share/doc/tankopencode"
MANDIR="$DESTDIR$PREFIX/share/man/man1"
COMPDIR="$DESTDIR$PREFIX/share/bash-completion/completions"
APPDIR="$DESTDIR$PREFIX/share/applications"

if [[ "$UNINSTALL" -eq 1 ]]; then
    rm -f "$BINDIR/tankopencode"
    rm -rf "$LIBDIR"
    rm -rf "$DOCDIR"
    rm -f "$MANDIR/tankopencode.1.gz"
    rm -f "$COMPDIR/tankopencode"
    rm -f "$APPDIR/tankopencode.desktop"
    echo "Uninstalled TankOpenCode from $PREFIX"
    echo "User preferences and logs were left untouched:"
    echo "  \${XDG_CONFIG_HOME:-~/.config}/tankopencode"
    echo "  \${XDG_STATE_HOME:-~/.local/state}/tankopencode"
    exit 0
fi

if [[ -d "$SCRIPT_DIR/lib/tankopencode" ]]; then
    SRC="$SCRIPT_DIR"
elif [[ -d "$SCRIPT_DIR/../lib/tankopencode" ]]; then
    SRC="$(cd "$SCRIPT_DIR/.." && pwd)"
else
    echo "error: cannot find the tankopencode source files" >&2
    exit 1
fi

install -d "$BINDIR" "$LIBDIR/tankopencode" "$DOCDIR" "$MANDIR" "$COMPDIR" "$APPDIR"

# Replace the Python package directory so stale modules cannot linger.
rm -rf "$LIBDIR/tankopencode"
install -d "$LIBDIR/tankopencode"
install -m 0644 "$SRC"/lib/tankopencode/*.py "$LIBDIR/tankopencode/"
install -m 0755 "$SRC/bin/tankopencode" "$BINDIR/tankopencode"

install -m 0644 "$SRC/README.md" "$DOCDIR/README.md"
install -m 0644 "$SRC/CHANGELOG.md" "$DOCDIR/CHANGELOG.md"
install -m 0644 "$SRC/LICENSE" "$DOCDIR/LICENSE"
if [[ -d "$SRC/docs" ]]; then
    install -m 0644 "$SRC"/docs/*.md "$DOCDIR/"
fi
if [[ -f "$SRC/man/tankopencode.1" ]]; then
    gzip -9nc "$SRC/man/tankopencode.1" > "$MANDIR/tankopencode.1.gz"
    chmod 0644 "$MANDIR/tankopencode.1.gz"
fi
if [[ -f "$SRC/completions/tankopencode.bash" ]]; then
    install -m 0644 "$SRC/completions/tankopencode.bash" "$COMPDIR/tankopencode"
fi
if [[ -f "$SRC/packaging/tankopencode.desktop" ]]; then
    install -m 0644 "$SRC/packaging/tankopencode.desktop" "$APPDIR/tankopencode.desktop"
fi

echo "Installed TankOpenCode to $PREFIX"
echo "Run: $PREFIX/bin/tankopencode"
case ":$PATH:" in
    *":$PREFIX/bin:"*) ;;
    *) echo "Note: $PREFIX/bin is not on your PATH." ;;
esac
