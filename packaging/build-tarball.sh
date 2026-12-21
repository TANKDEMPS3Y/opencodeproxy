#!/usr/bin/env bash
# Build a self-contained release tarball with a generic install.sh.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VERSION="$(tr -d '[:space:]' < "$ROOT/VERSION")"
OUT_DIR="$ROOT/dist"
NAME="tankopencode-$VERSION"
STAGE="$OUT_DIR/$NAME"
ARCHIVE="$OUT_DIR/$NAME-linux.tar.gz"

rm -rf "$STAGE" "$ARCHIVE"
mkdir -p "$STAGE"

cp -a "$ROOT/bin" "$ROOT/lib" "$ROOT/docs" "$ROOT/man" "$ROOT/completions" "$ROOT/powershell" "$STAGE/"
install -d "$STAGE/packaging"
install -m 0644 "$ROOT/packaging/tankopencode.desktop" "$STAGE/packaging/"
install -m 0755 "$ROOT/packaging/install.sh" "$STAGE/install.sh"
install -m 0644 "$ROOT/VERSION" "$ROOT/README.md" "$ROOT/LICENSE" "$ROOT/CHANGELOG.md" "$STAGE/"
install -m 0755 "$ROOT/install.sh" "$STAGE/install.sh"
install -m 0644 "$ROOT/install.ps1" "$STAGE/install.ps1"

# Strip build artifacts from the staged copy.
find "$STAGE" -name '__pycache__' -type d -prune -exec rm -rf {} +
find "$STAGE" -name '*.py[co]' -delete

tar -czf "$ARCHIVE" -C "$OUT_DIR" "$NAME"
rm -rf "$STAGE"

(
    cd "$OUT_DIR"
    sha256sum "$(basename "$ARCHIVE")" > "$(basename "$ARCHIVE").sha256"
)

echo "Built: $ARCHIVE"
ls -lh "$ARCHIVE"
