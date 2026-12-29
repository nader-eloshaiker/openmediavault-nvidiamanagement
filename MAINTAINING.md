# Maintaining

How changes and releases work in this repository, and how they reach the omv-extras fork. This file stays in this repository; it is never sent to a fork.

## The repositories

| Repository | Role |
|-|-|
| `nader-eloshaiker/openmediavault-nvidiamanagement` (`origin`) | The source. All development happens here: README, design, issues, GitHub releases, and the website in `docs/` (GitHub Pages from `main /docs`, https://nader-eloshaiker.github.io/openmediavault-nvidiamanagement/), which is never sent to the fork. |
| `OpenMediaVault-Plugin-Developers/openmediavault-nvidiamanagement` (`upstream`) | The omv-extras fork, made on 2026-12-08 by its maintainer, Aaron Murray (`ryecoaaron`). omv-extras builds its package from here (8.0.0 is in its OMV 8 index). We have read access only. |

The fork receives one pull request per release, not one per change, so reviewing it stays light for its maintainer. Translators' questions come through the forum thread and Transifex; the maintainer adds the locale files on the fork.

Name the repository on every `gh` command once an `upstream` remote exists, because `gh` then picks it by default: `--repo nader-eloshaiker/openmediavault-nvidiamanagement` for this one.

## Day to day

1. Branch from `main`, commit (`git commit -s`), push the branch and open a pull request here.
2. CI must pass (`build`). `main` is protected: no direct pushes, no force-pushes, linear history.
3. Squash-merge, or rebase-merge to keep someone else's commits under their name.

## Releasing

Releases come from `main` through release-please (owner, 2026-12-29).

1. **Title every pull request as a conventional commit.** It is
   squash-merged under its title, and release-please reads that title;
   the CI job `pr-title` refuses any other.
   - `feat:` and `fix:` make a release, and their titles are its notes:
     the `debian/changelog` entry, which also goes to the fork. Use them
     only for changes to files the plugin installs, and write them
     for the NAS owner.
   - `docs:`, `test:`, `build:`, `ci:`, `refactor:`, `style:` and `chore:`
     make no release.
2. **release-please keeps the release pull request.** After each push to
   `main`, `release-please.yml` opens or updates `chore: release 8.0.N`.
   Every release raises the last number by one. It holds the version
   (`.release-please-manifest.json`, `version.txt`), the notes
   (`CHANGELOG.md`) and the `debian/changelog` entry, which the workflow
   writes on the pull request's branch with `tools/release-changelog.py`,
   dated never earlier than the entry before it. Edit the entry's words
   on that branch just before merging if they need it: release-please
   rewrites the branch whenever `main` moves.
3. **Merge the release pull request.** release-please tags the merge
   commit `v8.0.N` and creates a **draft** release. The tag's CI run
   checks the tag against `debian/changelog`, builds the package, adds it
   to the draft and publishes it. If that run does not start, run
   `gh workflow run ci.yml --ref v8.0.N`.

release-please runs with the secret `RELEASE_PLEASE_TOKEN`, a
fine-grained personal access token of the owner with **Contents** and
**Pull requests** set to read and write on this repository. The workflow
token cannot do it: a pull request it opens runs no checks, so `build`
never passes, and only an admin may create a `v*` tag (ruleset "release
tags"). Without the secret the workflow does nothing, and a tag pushed by
an admin still releases as before; then set
`.release-please-manifest.json` to that version in the next pull request.

A release is made only from a commit on main: the release job stops on a tag
anywhere else, so even this token, which acts as an admin, cannot get its
own code released. The token has no expiry date: that check, not an expiry,
limits what a stolen token can do.

## What omv-extras expects

Learnt from openmediavault-spindown, which is in omv-extras. Its maintainer has few rules; these are the ones that matter:

- **Only the package and its README go to the fork.** No website, design docs, agent docs, tools, tests or CI. `tools/upstream-release.sh` enforces this (below).
- **No counting users** in the plugin or its docs: no analytics, no visitor counter, no phone-home, no install counter. No install script and no apt repository of our own for a plugin that is in omv-extras.
- **Translations are his.** He creates `usr/share/openmediavault/locale/` (a `.pot` and one `.po` per language) from the plugin's strings and refreshes them through Transifex. Never create or edit locale files here; bring his commits back instead (below).
- **File modes:** he sets them on the fork. On the spindown fork his first commit made the systemd unit in `debian/` executable; on this fork ("fix permissions", 2026-12-08) he set the `.path` unit and the maintainer scripts (`postinst`, `prerm`, `postrm`) to 644, which this repository now follows. Do not change modes in `debian/` on our side.
- **He publishes only when asked.** Merging a pull request on the fork does not put the package in the omv-extras repository. Each release is a fork pull request, then a clear "please publish 8.0.N".
- **The owner stays the maintainer.** He does not use the plugin; issues and fixes stay with us.
- **`debian/control`:** `Maintainer` is the owner's GitHub noreply address, `Homepage`, `Vcs-Git` and `Vcs-Browser` point to this repository, not the fork.
- **Expect the hardware question.** For spindown he asked whether the plugin belonged in OMV core and whether it was tied to particular hardware. The answer here: OMV core stays hardware-neutral and will not depend on NVIDIA's non-free tools, the plugin works with any NVIDIA card the driver supports in any box, and on a box without an NVIDIA card or driver it installs and runs harmlessly and changes nothing on the system: the pages say no card or driver was found and the Health tab says what is missing. **Known gap to fix before asking:** with email notifications on, the monitor would mail that the driver is missing, which is noise on a box with no NVIDIA card. It should stay quiet when there is no NVIDIA card at all. This waits for the owner's plan for notifications.
- **README install steps** say "System › Plugins" only once the package is actually in the omv-extras package index; until then they point to the `.deb` in the GitHub releases.

## Sending a release to the fork

Before a release goes to the fork:

1. **It changes what the package installs.** A release with only README, website or docs changes stays a GitHub release; those changes go with the next real one. 8.0.1 (translations the fork already had, the Python 3.11 dependency) was not sent for this reason.
2. **The fork's own commits are here** (see "Changes made on the fork" below). The script stops if they are not.
3. **Install driver and Remove driver were tested on real hardware** with [docs/testing-driver-install.md](https://github.com/nader-eloshaiker/openmediavault-nvidiamanagement/blob/main/docs/testing-driver-install.md), if `nvidiamgmt-driver` or the driver page changed since the last test.
4. **The owner said OK.**

Then:

```sh
git remote add upstream https://github.com/OpenMediaVault-Plugin-Developers/openmediavault-nvidiamanagement.git
tools/upstream-release.sh v8.0.N
```

The script builds a local branch `omv-extras/v8.0.N`. It starts from the fork's `main` and makes the paths in `TO_FORK` (at the top of the script) match the tag: `debian/`, `srv/`, `usr/`, `images/`, `README.md`, `LICENSE`, `.gitignore` and `.gitattributes`. Nothing else goes to the fork. A new top-level file or folder stays here too, until it is added to `TO_FORK`.

The result is one commit, `openmediavault-nvidiamanagement 8.0.N`, with the changelog entry as its message. The script never pushes. It stops, and keeps nothing, when:

- the fork has commits that this repository does not have yet, so that a release never undoes work done on the fork;
- a path in `TO_FORK` is missing from the tag (a typo, or a folder that was renamed). `images/` holds the README screenshots;
- anything outside `TO_FORK` would be added or changed on the fork.

Files outside `TO_FORK` that our own commits once put on the fork come off it with the next release. Files the fork's maintainer added there stay. `tests/test_upstream_release.py` covers all of this against throwaway repositories, and runs in CI.

Then:

1. Review what the fork will receive: `git diff upstream/main omv-extras/v8.0.N`.
2. Push the branch here and open the pull request against the fork's `main`. The script prints both commands.
3. Once it is merged, ask for it to be published, then delete the branch.

### The first release to the fork

The fork was made from this repository's whole `main` (2026-12-08), so it still has the website, design, tests, tools, CI and the contributing and agent files. The first release takes them off: about 40 files and 4,700 lines deleted, next to the package changes. Say why in the pull request, so that the deletions do not look like a mistake. Text to start from (fill in the version and the changelog lines):

```text
openmediavault-nvidiamanagement 8.0.N

Package changes:
- <the debian/changelog entry>

This pull request also removes the files the fork got when it was made
from my whole repository: the website (docs/), tests, tools, CI, and the
contributing and agent docs. They stay in
nader-eloshaiker/openmediavault-nvidiamanagement, and the fork keeps only
the package and its README, like openmediavault-spindown. Your
translations and file modes are unchanged. Later releases will only
change the package.
```

Once it is merged, ask on the pull request: "Please publish 8.0.N." Releases after the first need only the changelog lines.

`README.md` goes to the fork as it is. Keep it correct in both places: images from `images/`, and links to other files in this repository as full URLs rather than relative paths.

## Changes made on the fork

The fork's maintainer sometimes commits there directly (packaging fixes, translations). Bring those commits here before the next release:

```sh
git fetch upstream
git cherry main upstream/main     # + lines are missing here, apart from
                                  # our own release commits
git switch -c sync/upstream main
git cherry-pick <commit>...       # each missing commit, oldest first
git push -u origin sync/upstream
gh pr create --repo nader-eloshaiker/openmediavault-nvidiamanagement --base main --head sync/upstream
```

Rebase-merge that pull request, so the commits keep their author.
