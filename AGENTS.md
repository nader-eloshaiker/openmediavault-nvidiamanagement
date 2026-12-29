# AGENTS.md

openmediavault-nvidiamanagement: an OpenMediaVault 8 plugin that shows and manages NVIDIA GPUs: status, GPU processes and the container each belongs to, health checks for the driver and kernel, and notifications. A small Python daemon (`usr/sbin/nvidiamgmtd`) reads `nvidia-smi -q -x` and the kernel log as an unprivileged user and writes `/run/nvidiamgmtd/status.json`; OMV (PHP RPC, salt, YAML workbench) configures it and shows the result. The design, phases and limits are in [docs/design.md](docs/design.md).

## Rules that always apply

1. **AI attribution is welcome** (owner, 2026-12-17), in the form upstream openmediavault's AI policy asks for: an `Assisted-by: Claude Code (<model id>)` trailer before `Signed-off-by:` in each commit Claude helped with, and the AI box ticked in pull request templates that have one. No session links or "Generated with" lines. Commits are signed off (`git commit -s`) by the owner.
2. **No personal data in the repo**: no IP addresses, host names, GPU serial numbers or UUIDs. Use `NAS_HOST` and "the reference test NAS". Fixtures are sanitised.
3. **Security from day one**: every RPC method calls `validateMethodContext` with `OMV_ROLE_ADMINISTRATOR`; nothing is `OMV_ROLE_EVERYONE`. OMV's `\OMV\System\Process` joins its arguments into a shell command line without escaping, so every argument goes through `escapeshellarg()`, constants included. No user input reaches a shell or a template unescaped. Process, container and project names and kernel messages are untrusted text: shown only in columns with `cellTemplateName: text`, never in a `template` cell. On OMV 8 a column without a cell template is drawn as HTML (sanitized, but links and images get through), so every column names one; `tests/test_workbench.py` checks it.
4. **The daemon never changes the GPU** and runs unprivileged (`DynamicUser`). Anything that changes hardware is phase 2, done by engined as root, and needs the owner's OK to test.
5. **Versions are PEP 440** (`8.0.N`; major = OMV major; no `~`). New config fields need a confdb migration named after the next version (the version in `.release-please-manifest.json` plus one in the last place); release-please makes the version bump. Defaults live only in the datamodel.
6. **No Linux knowledge needed in the UI**: plain words, clicks not free text.
7. **The test NAS is shared and may be mid-change**: read its terminal before typing, start read-only, and ask the owner before installing anything or changing its configuration. Never touch the owner's production NAS.
8. Run `make test` before every build.
9. **Development happens in `nader-eloshaiker/openmediavault-nvidiamanagement`.** Work on a branch there, open a pull request and let CI pass; never push to its `main`. The plugin is in omv-extras: its fork, `OpenMediaVault-Plugin-Developers/openmediavault-nvidiamanagement`, gets one pull request per release, only with the owner's OK. Never create locale files (omv-extras makes them). The process and what omv-extras expects are in [MAINTAINING.md](https://github.com/nader-eloshaiker/openmediavault-nvidiamanagement/blob/main/MAINTAINING.md).
10. **Releases come from release-please** ([MAINTAINING.md](MAINTAINING.md)). Title every pull request as a conventional commit (`feat:`, `fix(scope):`, `docs:`, `test:`, `ci:`, `chore:` ...): it is squash-merged under that title, and the CI job `pr-title` refuses any other. Only `feat:` and `fix:` (and `perf:`, `revert:`) make a release, and their titles become the release notes, so write them for the NAS owner; give a change that leaves the installed package as it was another type. Never bump the version, write `CHANGELOG.md` or a `debian/changelog` entry, edit `.release-please-manifest.json` or `version.txt`, or push a tag by hand: release-please's pull request `chore: release <version>` carries all of them, and merging it releases, with the owner's OK. CI releases only a tag on a commit of `main`. After the release, the omv-extras fork gets its pull request from `tools/upstream-release.sh v<version>`, also only with the owner's OK.

## Layout

| Path | What |
|-|-|
| `usr/sbin/nvidiamgmtd` | the daemon (`run`, `status`, `sample`, `send-mail`) |
| `tests/` | unit tests and sanitised `nvidia-smi -q -x` fixtures |
| `srv/salt/omv/deploy/nvidiamanagement/` | writes `/etc/nvidiamgmtd/nvidiamgmtd.json`, starts/stops the daemon and the mail path unit |
| `usr/share/openmediavault/` | datamodels, RPC (`NvidiaManagement`), engine module, workbench pages (System › NVIDIA GPU) and dashboard widgets |
| `debian/` | packaging; units `nvidiamgmtd.service`, `nvidiamgmt-notify.path`/`.service` |
| `docs/` | the website (GitHub Pages from `main /docs`, https://nader-eloshaiker.github.io/openmediavault-nvidiamanagement/); never sent to the fork. `docs/seo-notes.md` has its settings |
| `docs/design.md` | the design (left out of the website) |
| `docs/testing-driver-install.md` | how to test Install driver and Remove driver on real hardware before a release |
| `tools/` | `nas-deploy.sh` (test NAS install), `upstream-release.sh` (release branch for the omv-extras fork) |
| `MAINTAINING.md` | pull requests, releases, and the omv-extras fork |

## Commands

```sh
make test                      # unit tests, no GPU needed; Python 3.11 or newer
make docker-deb                # build the .deb in Docker (any OS)
make deploy NAS=root@NAS_HOST  # install on a test NAS over SSH (owner's OK first)
```
