## What and why

<!-- What does this change, and what problem does it solve? -->

## Tested on

<!-- "Unit tests only", or the GPU model, driver version, OMV version and
what you checked (the Overview tab, a container on the Programs tab, a
notification...). Leave out host names, IP addresses, GPU serial numbers
and UUIDs. -->

## Checklist

- [ ] The title is a conventional commit (`feat:`, `fix:`, `docs:`, ...);
      `feat` and `fix` titles are the release notes
- [ ] `make test` passes
- [ ] Every new RPC method checks for the administrator role
- [ ] Every argument to `\OMV\System\Process` goes through `escapeshellarg()`
- [ ] Every table column names a cell template; program and container
      names and kernel text only in `text` cells, never in a `template` cell
- [ ] The daemon still only reads: it changes no GPU setting
- [ ] New config fields: a confdb migration named after the next version
- [ ] Settings in the UI are clicks in plain words, not free text
- [ ] README updated if behaviour changed
