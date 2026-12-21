VERSION := $(shell cat VERSION)
PREFIX ?= /usr/local
DESTDIR ?=
PYTHON ?= python3

.PHONY: all test check e2e deb tarball dist github-zip install uninstall clean

all: test

test:
	PYTHONPATH=lib $(PYTHON) -m unittest discover -s tests -v

check:
	$(PYTHON) -m compileall -q lib bin tests
	bash -n packaging/install.sh packaging/build-deb.sh packaging/build-tarball.sh

e2e:
	$(PYTHON) tests/e2e_opencode.py

deb:
	packaging/build-deb.sh

tarball:
	packaging/build-tarball.sh

dist: deb tarball

github-zip: dist
	$(PYTHON) packaging/build-repository-zip.py

install:
	packaging/install.sh --prefix "$(PREFIX)" --destdir "$(DESTDIR)"

uninstall:
	packaging/install.sh --prefix "$(PREFIX)" --destdir "$(DESTDIR)" --uninstall

clean:
	rm -rf dist/* build
	find . -name '__pycache__' -type d -prune -exec rm -rf {} +
	find . -name '*.py[co]' -delete
