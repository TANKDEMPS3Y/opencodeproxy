# Packaging Guide

## Prerequisites

- Python 3.8+ (for running tests; the installed app needs Python 3 at runtime)
- `dpkg-deb`, `gzip`, `tar`, `sha256sum` for building packages
- `bash` and `install` (coreutils)

## Build both artifacts

```sh
make dist
make github-zip
```

This runs:

- `packaging/build-deb.sh` → `dist/tankopencode_<version>_all.deb`
- `packaging/build-tarball.sh` → `dist/tankopencode-<version>-linux.tar.gz`
- `packaging/build-repository-zip.py` → `dist/tankopencode-github-repository-v<version>.zip`

Each artifact has a matching `.sha256` file.

The repository ZIP contains the source tree, PowerShell launcher, documentation,
and current Linux release artifacts. It has no `.git` metadata; extract it and
initialize or upload the files to create a GitHub repository.

## Debian package

`packaging/build-deb.sh` stages a minimal filesystem under a temporary
directory, generates `DEBIAN/control`, `md5sums`, maintainer scripts and a
compressed Debian changelog, then calls `dpkg-deb --root-owner-group --build`.

Installed files:

| Path | Purpose |
| --- | --- |
| `/usr/bin/tankopencode` | Entry point |
| `/usr/lib/tankopencode/tankopencode/*.py` | Python package |
| `/usr/share/doc/tankopencode/` | README, CHANGELOG, LICENSE, docs, copyright |
| `/usr/share/man/man1/tankopencode.1.gz` | Man page |
| `/usr/share/bash-completion/completions/tankopencode` | Bash completion |
| `/usr/share/applications/tankopencode.desktop` | Desktop entry |

Package metadata:

- `Architecture: all` (pure Python)
- `Depends: python3 (>= 3.8)`
- `Recommends: whiptail | dialog`

Install and remove:

```sh
sudo apt install ./dist/tankopencode_1.1.0_all.deb
sudo apt remove tankopencode
```

The entry point resolves its library from `/usr/lib` (or `/usr/local/lib` for
the tarball install), so it works from either prefix.

## Tarball and generic installer

`packaging/build-tarball.sh` creates a directory named
`tankopencode-<version>/` containing `bin/`, `lib/`, `docs/`, `man/`,
`completions/`, `powershell/`, `packaging/tankopencode.desktop`, `VERSION`,
`README.md`, `LICENSE`, `CHANGELOG.md`, and a root-level `install.sh`.

`install.sh` (also available as `packaging/install.sh` in the source tree)
supports:

```sh
./install.sh                       # /usr/local (needs root)
./install.sh --prefix "$HOME/.local"
./install.sh --prefix /usr --destdir /tmp/stage   # packaging
./install.sh --uninstall
```

It removes stale Python modules before copying, installs docs, man page,
completion and desktop entry, and leaves user configuration and logs alone on
uninstall.

## Versioning

`VERSION` is the single source of truth for the application, package and
changelog version. Update it together with `CHANGELOG.md` when releasing.

## Testing before release

```sh
make check     # compile Python, syntax-check shell scripts
make test      # unit + integration tests (no external network required)
make e2e       # optional real OpenCode test (requires network and login)
make dist
make github-zip
```

Then verify the artifacts in a clean environment:

```sh
# Debian/Ubuntu
sudo apt install ./dist/tankopencode_1.1.0_all.deb
tankopencode --version
man tankopencode | head

# Tarball
tar tzf dist/tankopencode-1.1.0-linux.tar.gz | head
```

## Adding a new distribution format

The install layout is intentionally simple: an executable in
`<prefix>/bin/tankopencode`, a Python package in
`<prefix>/lib/tankopencode/tankopencode/`, and optional docs/man/completion.
An RPM spec, Arch `PKGBUILD`, or AppImage wrapper only needs to reproduce that
layout and declare `python3` as a runtime dependency.
