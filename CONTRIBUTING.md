# Contributing

Thanks for helping. Issues and pull requests are welcome, especially
reports from GPU models and driver versions the plugin has not been
tested with.

## Before you start

- Read [AGENTS.md](AGENTS.md) for the rules that always apply (they are
  for people too).
- For anything larger than a fix, open an issue first so we can agree on
  the approach. The design and the planned phases are in
  [docs/design.md](docs/design.md).

## Making a change

```sh
make test         # unit tests, no GPU needed; Python 3.11 or newer
make docker-deb   # build the .deb in Docker (any OS)
```

- CI runs the tests, Python/PHP/JSON/YAML/shell syntax checks, the
  package build and lintian on every pull request. Workflows from
  first-time contributors start once the maintainer approves them.
- The monitor only reads: it never changes a GPU setting and runs as an
  unprivileged user. Settings that change the card are a later phase,
  done by OMV as root.
- Every RPC method is for administrators only. Every argument to
  `\OMV\System\Process` goes through `escapeshellarg()`. Program and
  container names are shown only in plain columns.
- New `nvidia-smi` output layouts get a sanitised fixture in `tests/`
  (serial numbers, UUIDs and bus IDs replaced).
- New config fields need a confdb migration, named after the next
  version; release-please makes the version bump. Versions are PEP 440: `8.0.N`.
- Title the pull request as a [conventional commit](https://www.conventionalcommits.org)
  (`feat: ...`, `fix: ...`, `docs: ...`, `chore: ...`, with an optional
  scope). It is squash-merged under that title, and release-please makes
  the version and the release notes from it, so write `feat` and `fix`
  titles for the NAS owner. CI checks the title.
- Commit messages: an imperative subject, and a body explaining why.
- `main` is protected: every change reaches it through a pull request
  from a branch, including the maintainer's, and CI must pass first.
  Rebase on `main` rather than merging it in; pull requests are squashed
  or rebased, never merged with a merge commit.
- Don't include host names, IP addresses, GPU serial numbers or UUIDs in
  code, docs, logs or screenshots.

Changes to the monitor are tested on a real NAS with an NVIDIA card
before release. If you tested on your own hardware, say which GPU,
driver and what you checked in the pull request.

## Releases

release-please keeps a release pull request on `main`; merging it tags
`v<version>`, and CI builds the package and publishes the GitHub release.

## Code of conduct

Everyone taking part is expected to follow the
[code of conduct](CODE_OF_CONDUCT.md).
