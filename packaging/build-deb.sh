#!/usr/bin/env bash
# Build a Debian/Ubuntu .deb package into dist/.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VERSION="$(tr -d '[:space:]' < "$ROOT/VERSION")"
ARCH="${ARCH:-all}"
OUT_DIR="$ROOT/dist"
PACKAGE="tankopencode"
OUT="$OUT_DIR/${PACKAGE}_${VERSION}_${ARCH}.deb"

for tool in dpkg-deb gzip install find xargs sed md5sum; do
    if ! command -v "$tool" >/dev/null 2>&1; then
        echo "error: required build tool '$tool' is not installed" >&2
        exit 1
    fi
done

STAGE="$(mktemp -d "${TMPDIR:-/tmp}/tankopencode-deb.XXXXXX")"
trap 'rm -rf "$STAGE"' EXIT

install -d "$STAGE/DEBIAN" \
    "$STAGE/usr/bin" \
    "$STAGE/usr/lib/$PACKAGE/$PACKAGE" \
    "$STAGE/usr/share/doc/$PACKAGE" \
    "$STAGE/usr/share/man/man1" \
    "$STAGE/usr/share/bash-completion/completions" \
    "$STAGE/usr/share/applications"

# Application
install -m 0755 "$ROOT/bin/tankopencode" "$STAGE/usr/bin/tankopencode"
install -m 0644 "$ROOT"/lib/tankopencode/*.py \
    "$STAGE/usr/lib/$PACKAGE/$PACKAGE/"

# Documentation
install -m 0644 "$ROOT/README.md" "$STAGE/usr/share/doc/$PACKAGE/README.md"
install -m 0644 "$ROOT/CHANGELOG.md" "$STAGE/usr/share/doc/$PACKAGE/CHANGELOG.md"
install -m 0644 "$ROOT/LICENSE" "$STAGE/usr/share/doc/$PACKAGE/LICENSE"
install -m 0644 "$ROOT"/docs/*.md "$STAGE/usr/share/doc/$PACKAGE/"
install -m 0644 "$ROOT/packaging/deb/copyright" \
    "$STAGE/usr/share/doc/$PACKAGE/copyright"
sed -e "s/@VERSION@/$VERSION/g" -e "s/@DATE@/$(date -R)/g" \
    "$ROOT/packaging/deb/changelog.in" \
    | gzip -9n > "$STAGE/usr/share/doc/$PACKAGE/changelog.Debian.gz"
chmod 0644 "$STAGE/usr/share/doc/$PACKAGE/changelog.Debian.gz"

# Man page, shell completion, desktop entry
gzip -9nc "$ROOT/man/tankopencode.1" > "$STAGE/usr/share/man/man1/tankopencode.1.gz"
chmod 0644 "$STAGE/usr/share/man/man1/tankopencode.1.gz"
install -m 0644 "$ROOT/completions/tankopencode.bash" \
    "$STAGE/usr/share/bash-completion/completions/tankopencode"
install -m 0644 "$ROOT/packaging/tankopencode.desktop" \
    "$STAGE/usr/share/applications/tankopencode.desktop"

# Debian control metadata
SIZE="$(du -sk "$STAGE/usr" | cut -f1)"
sed -e "s/@VERSION@/$VERSION/g" -e "s/@SIZE@/$SIZE/g" \
    "$ROOT/packaging/deb/control.in" > "$STAGE/DEBIAN/control"
chmod 0644 "$STAGE/DEBIAN/control"
install -m 0755 "$ROOT/packaging/deb/postinst" "$STAGE/DEBIAN/postinst"
install -m 0755 "$ROOT/packaging/deb/postrm" "$STAGE/DEBIAN/postrm"

(
    cd "$STAGE"
    find usr -type f -print0 | sort -z | xargs -0 md5sum > DEBIAN/md5sums
)
chmod 0644 "$STAGE/DEBIAN/md5sums"

chmod 0755 "$STAGE"
install -d "$OUT_DIR"
rm -f "$OUT"
if dpkg-deb --help 2>&1 | grep -q -- '--root-owner-group'; then
    dpkg-deb --root-owner-group --build "$STAGE" "$OUT" >/dev/null
else
    dpkg-deb --build "$STAGE" "$OUT" >/dev/null
fi

(
    cd "$OUT_DIR"
    sha256sum "$(basename "$OUT")" > "$(basename "$OUT").sha256"
)

echo "Built: $OUT"
ls -lh "$OUT"
