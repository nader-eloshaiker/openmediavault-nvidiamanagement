# Developer helpers. The package itself builds with plain debhelper.
.PHONY: test deb docker-deb deploy clean

# The tests need Python 3.11 or newer, the package's minimum (debian/control).
# Use the first python3 that is new enough; override with make test PYTHON=...
ifndef PYTHON
PYTHON := $(shell for p in python3 python3.14 python3.13 python3.12 python3.11 \
	/opt/homebrew/bin/python3 /usr/local/bin/python3; do \
	command -v $$p >/dev/null 2>&1 && \
	$$p -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null && \
	{ command -v $$p; break; }; done)
endif

test:
	@test -n "$(PYTHON)" || { echo "make test needs Python 3.11 or newer (the package's minimum); none found" >&2; exit 1; }
	$(PYTHON) -m unittest discover -s tests -v

# Requires a Debian 13 build host: apt install build-essential debhelper fakeroot
deb:
	dpkg-buildpackage -us -uc -b

# Build on any Docker host (e.g. macOS); the .deb lands in dist/.
DEBIAN_IMAGE ?= debian:trixie
docker-deb:
	mkdir -p dist
	docker run --rm -v "$(CURDIR)":/src:ro -v "$(CURDIR)/dist":/dist $(DEBIAN_IMAGE) sh -ec '\
		apt-get update -qq && \
		apt-get install -y -qq --no-install-recommends build-essential debhelper fakeroot git python3 >/dev/null && \
		cp -r /src /build && cd /build && rm -rf dist && \
		python3 -m unittest discover -s tests && \
		dpkg-buildpackage -us -uc -b && cp ../*.deb /dist/'
	ls -l dist/*.deb

# Install the newest dist/*.deb on a test NAS: make deploy NAS=root@host
deploy:
	tools/nas-deploy.sh $(NAS)

clean:
	fakeroot debian/rules clean
