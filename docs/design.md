# openmediavault-nvidiamanagement: design

Status: approved 2026-12-04; phase 1 built and tested on the reference test NAS. Repository and Debian package `openmediavault-nvidiamanagement`, OMV 8 (Debian 13 trixie).

The plugin shows and manages NVIDIA GPUs in openmediavault. Phase 1 is status and visibility; phases 2 to 4 are designed here so phase 1 does not paint us into a corner, but only phase 1 gets built until the owner says otherwise.

## 1. Why a separate plugin

- Core openmediavault is hardware-neutral and will not take a dependency on NVIDIA's non-free tools. GPUs go into all kinds of boxes, not only QNAPs, so this does not belong in openmediavault-qnap either.
- OMV-Extras hosts it since 2026-12-08, like openmediavault-spindown. That needs: GPL-3+, Debian packaging that builds with plain debhelper, no bundled binaries, no downloads at install time (the phase 4 driver button installs through apt only when the owner clicks it), and nothing that fights another OMV-Extras plugin (openmediavault-compose, openmediavault-k8s).
- The only GPU code today is `gpu_usage()` in openmediavault-qnap's `qnapd` (front LCD page). It stays there; the two plugins do not depend on each other.

## 2. Prior art: routmoute/openmediavault-nvidiastats

Read on 2026-12-04 (7 stars, 1 fork, last commit 2026-03-11, not in OMV-Extras). Nothing is copied from it: the README says GPL-3.0 but the repository has no LICENSE file.

What it does: five dashboard widgets (load, VRAM, temperature, power, fan), a collectd exec script that runs `nvidia-smi` five times per interval as `nobody`, and RRD graphs under Diagnostics › Performance Statistics. GPU 0 only.

What I would not repeat:

- Every RPC method is `OMV_ROLE_EVERYONE`.
- The `nvidia-smi` commands come from environment variables (`OMV_NVIDIA_GPU_*_COMMAND`) and run through a shell string.
- No error handling: an `N/A` or a missing driver becomes `intval("")`.
- `debian/postinst` runs `chmod +x /usr/local/bin/nvidia-collectd-gpu` under `set -e`, but the script ships in `/usr/bin` since the "move bin" commit. Unless I misread it, a fresh install fails in postinst. Worth telling the author.
- It writes `/etc/collectd/collectd.conf.d/` directly instead of through OMV's collectd salt state.

**Recommendation: propose working together, and do not build history graphs in phase 1.** Graphs are the one thing it does that we do not, and two plugins drawing the same RRD graphs would confuse users. The offer: we keep their plugin's scope (history graphs) and fix the issues above in a pull request to their repo, or, if they prefer, they fold the graphs into this plugin with credit. Either way they need to add a LICENSE file first. Until they answer, phase 1 ships no RRD graphs and uses different widget IDs and collectd names, so both can be installed side by side. A draft message is kept outside the repository until the owner decides to send it.

## 3. Facts from the test NAS (read-only, 2026-12-04)

These shape the design. They come from a read-only look at the reference test NAS; nothing was changed.

| What | Found |
|-|-|
| openmediavault | 8.8.2-1, Debian 13 trixie |
| Kernel | Proxmox kernel `7.0.14-31-pve` (OMV-Extras option); a second kernel `6.17.13-21-pve` installed |
| Card | NVIDIA RTX 2000 Ada Generation (AD107GL, workstation, 16 GB, 70 W) |
| Driver | 620.70.10, **open** kernel modules (`nvidia-kernel-open-dkms`), from NVIDIA's CUDA repository for Debian 13 (`cuda-keyring`), not Debian's non-free archive |
| DKMS | `nvidia/620.70.10` built for both installed kernels |
| Modules loaded | `nvidia`, `nvidia_uvm`, `nvidia_modeset`, `nvidia_drm`, and also `nvidiafb` (the old framebuffer driver; NVIDIA recommends blacklisting it) |
| Persistence | `nvidia-persistenced` active; persistence mode Enabled |
| Power limit | 70 W now, default 70 W, allowed 30 to 70 W |
| ECC | supported, currently Disabled (Current and Pending) |
| MIG | N/A (as expected on this card) |
| Fan | reports 30 % |
| Clocks | max SM 3105 MHz, max memory 7001 MHz; one supported memory clock |
| PCIe | Gen 3 x8 capable; idles at Gen 1 x8 |
| Encoder/decoder | `utilization.encoder`, `utilization.decoder` readable |
| Throttle reasons | `clocks_event_reasons.active` readable (0x1 = idle) |
| `nvidia-smi -q -x` | 0.12 s; contains both `driver_version` and the new `kmd_version`, and both `cuda_version` and `cuda_umd_version` |
| `nvidia-smi -q` (text) | marks "Driver Version" and "CUDA Version" deprecated, "will be removed in CUDA 14.0" |
| NVML | `libnvidia-ml.so.1` loads from Python `ctypes` |
| Kernel log | no Xid errors this boot |
| Docker | 29.10.1, Compose v5.8.1, cgroup v2 with the systemd driver |
| Docker CDI | on: `docker info` lists CDI spec dirs `/etc/cdi`, `/run/cdi` with no `features` entry in `daemon.json` |
| Container Toolkit | `nvidia-container-toolkit` 1.20.2 from NVIDIA's CUDA repository; `nvidia-cdi-refresh.path` active; `/run/cdi/nvidia.yaml` already generated |
| `/etc/docker/daemon.json` | written by openmediavault-compose (data-root, log options, overlay2); **no** `nvidia` runtime |
| Plugins | openmediavault-compose 8.2.9, omvextrasorg 8.0.4; no openmediavault-k8s |
| Tools | `php`, `python3` present; `mokutil` not installed |

## 4. Architecture

```
            ┌──────────────────────────── nvidiamgmtd (Python, unprivileged) ───────────────────────────┐
            │ every N s: nvidia-smi -q -x  ──► parse ──► /run/nvidiamgmtd/status.json (0600)            │
            │ journalctl -k -f -o json      ──► Xid events ──┘                                          │
            │ every 10 min + on package change: driver/kernel check ────────┘                           │
            │ thresholds crossed ──► mail to root (only if OMV notification event is ticked)            │
            └───────────────────────────────────────────────────────────────────────────────────────────┘
                     ▲ /etc/nvidiamgmtd/nvidiamgmtd.json (salt)            │ status.json
                     │                                                     ▼
   conf.service.nvidiamanagement ──► salt state ──►            engined RPC "NvidiaManagement" (root, PHP)
                                                               + container names via docker/podman CLI
                                                                          │
                                                       workbench pages + dashboard widgets (admin only)
```

The pattern is the one openmediavault-qnap and openmediavault-spindown already use: a small Python daemon owns the hardware polling and writes a status file in `/run`; the PHP RPC service reads it; salt writes the daemon's config and starts or stops it.

### 4.1 The daemon: `nvidiamgmtd`

- Python 3, standard library only (no `pynvml`, no `defusedxml`; see 4.2 on XML).
- Runs **unprivileged**: `DynamicUser=yes`, `SupplementaryGroups=systemd-journal` (for the kernel log), `RuntimeDirectory=nvidiamgmtd`, `UMask=0077`, `NoNewPrivileges=yes`, `ProtectSystem=strict`, `ProtectHome=yes`, `PrivateTmp=yes`, `RestrictAddressFamilies=AF_UNIX`, `CapabilityBoundingSet=` (empty). Reading GPU state through `nvidia-smi` does not need root (`/dev/nvidia*` are 0666 by default). Anything that changes the GPU (phase 2) is done by engined as root, never by the daemon. To verify in the build: that `nvidia-smi` run as a non-root user lists other users' and containers' GPU processes. If it does not, the fallback is root with the same hardening minus `DynamicUser`.
- Every `interval` seconds (default 10, range 5 to 60) it runs `/usr/bin/nvidia-smi -q -x` and `nvidia-smi -q -d UTILIZATION` (section 4.2), parses them and writes `status.json` atomically (write `status.json.tmp` in its own runtime directory, `fsync`, `rename`). No files in `/tmp`.
- If the driver is not loaded it does not try to load it: `nvidia-smi` would load the modules through the setuid `nvidia-modprobe`; the daemon first checks `/proc/driver/nvidia/version` and only calls `nvidia-smi` when it exists.
- Without persistence mode, each `nvidia-smi` call initialises the driver (slow, and the GPU can never settle). The daemon reports this on the Health tab and suggests enabling `nvidia-persistenced`; it does not change it in phase 1.
- Follows the kernel log with `journalctl -k -f -o json --since now` (argv array) and picks out Xid lines with one anchored regex that accepts both forms seen in the wild, `NVRM: Xid (PCI:0000:0f:00): 79, ...` and `NVRM: Xid (0000:0f:00): 79, ...`; the `NVRM: GPU at ...: GPU-<uuid>` line before it maps the bus to a UUID. Keeps the last 50 in `status.json` with time, GPU, code and a plain meaning from a small built-in table of common Xids.
- Every 10 minutes, at start, and as soon as `/var/lib/dpkg/status` changes (any package installed or removed: Install driver, Remove driver, a kernel update): the driver and kernel check (section 4.4). Without the last one, the Health page showed "no driver module" for up to 10 minutes after Install driver.
- Notifications (section 4.5).
- `nvidiamgmtd status --json` prints the last status for debugging, like `qnapd status`.

### 4.2 How it talks to the GPU: `nvidia-smi -q -x`, not NVML

Decision: phase 1 reads everything from **one** `nvidia-smi -q -x` call per interval, plus one `nvidia-smi -q -d UTILIZATION` call for the utilisation samples.

- It is NVIDIA's documented interface, and it changes slowly, but NVIDIA says outright that "the output of NVSMI is not guaranteed to be backwards compatible". So: the parser reads each value by tag with a fallback list (for example `kmd_version`, then `driver_version`; `cuda_umd_version`, then `cuda_version`; driver 595 deprecated the old names, and on driver 620 the XML carries both), treats a missing tag or `N/A` as "not reported" rather than an error, and is unit-tested against captured XML from real drivers. A new driver that breaks a field shows up as one blank value, not a broken page.
- One call (0.12 s) returns everything phase 1 needs: name, UUID, VBIOS, bus ID, driver and CUDA versions, utilisation, encoder and decoder utilisation and sessions, memory, temperatures and the card's own slowdown and shutdown thresholds, power draw and limits (current, default, min, max), clocks and max clocks, PCIe generation and width (current and max), throttle reasons, persistence and compute mode, ECC mode, fan, and the process list with per-process memory.
- **Utilisation samples.** A single reading misses work done in short bursts: Plex transcodes a few seconds ahead at full speed and then waits, so on the test NAS a hardware transcode read 0 % on almost every 10-second reading while `nvidia-smi pmon` showed 10 to 17 % for one second in three. The driver keeps about 14 seconds of samples (71 on driver 620) with their highest and average values, which covers the default interval. Only the text report shows them (`-d` cannot be combined with `-x`), so the daemon reads that too, takes "Duration", "Max" and "Avg" of the GPU, ENC and DEC samples, and matches them to the XML's GPUs by bus ID. The Load, encoder and decoder bars and gauges show the peak, with "Peak X %, average Y %"; without samples (an older driver, a failed call) they show the single reading as before. The Details tab keeps the single reading.
- NVML through `ctypes` works too (checked: the library loads), but its structs are versioned (`nvmlProcessInfo_v1/v2/v3`, `_v2` setter functions) and a wrong struct layout reads garbage memory instead of failing cleanly. That risk is worth taking only for something `nvidia-smi` cannot do. Candidates for later: setting fan speed (if it works headless, see section 10) and per-process encoder sessions.
- Parsing: `xml.etree.ElementTree`. Process names inside the XML are chosen by whoever started the process, so they are untrusted text: kept as plain strings, length-limited, never used in a template, a path or a command. ElementTree does not fetch external DTDs; the only entity-expansion risk would be a hostile `nvidia-smi` binary, which would already be root. `defusedxml` is not in Debian's default Python, so not worth a dependency.
- Every call: absolute path, argv array, `LC_ALL=C`, a 10 s timeout, output size cap. No shell anywhere.

### 4.3 Which container a GPU process belongs to

For each process `nvidia-smi` reports, the daemon reads `/proc/<pid>/cgroup` (world-readable) and extracts a container ID with fixed patterns, and nothing else:

| Runtime | cgroup v2 path (systemd driver) | Pattern |
|-|-|-|
| Docker | `/system.slice/docker-<64 hex>.scope` | `^/system\.slice/docker-([0-9a-f]{64})\.scope` |
| Podman (root) | `/machine.slice/libpod-<64 hex>.scope` | `^/machine\.slice/libpod-([0-9a-f]{64})\.scope` |
| containerd / k3s | `/kubepods.slice/.../cri-containerd-<64 hex>.scope` | `^/kubepods\.slice/.../cri-containerd-([0-9a-f]{64})\.scope` |
| Docker, cgroupfs driver | `/docker/<64 hex>` | `/docker/([0-9a-f]{64})$` |
| none | anything else | shown as "Host" with the systemd unit if it is a `.service` |

The daemon stores only the runtime and the hex ID. The RPC (root) turns IDs into names with one `docker inspect --type container` of just those IDs (and `podman inspect` if installed) per request, printed as one JSON array per container (`[{{json .Id}},{{json .Name}},{{json .Config.Labels}}]`): a label can hold a newline, so plain text could fake a line for another container. It keeps only the IDs it asked for, and the first answer for each. Only IDs that match `^[0-9a-f]{64}$` reach the command, each through `escapeshellarg()`; no ID from the page ever reaches a command. Compose project and service come from the container labels `com.docker.compose.project` and `com.docker.compose.service`. Kubernetes pods: shown as "Kubernetes pod <short id>" in phase 1; names via `crictl` when openmediavault-k8s support arrives (phase 3).

Every pattern is anchored at a slice that only root can create. A local user can name a scope of their own `docker-<id>.scope` (`systemd-run --user --scope --unit=...`), and it lands under `/user.slice`; that process is shown as "Host" with its user service, not as the container whose ID it borrowed. Rootless Podman containers are shown the same way, since root's `podman` cannot name them anyway.

A process that exits between the `nvidia-smi` call and the `/proc` read is shown as "ended".

### 4.4 Driver and kernel check

Answers "will the GPU still work after the next reboot or kernel update?" without root:

- **No driver at all** (no `libnvidia-ml.so.*` and no `nvidia.ko*` for any installed kernel): one row, "Not installed. To install it, go to the Driver tab.", instead of the checks below, and nothing for the notifications to send. On a NAS before Install driver, the checks below would only show failures with the wrong advice (install headers, block `nouveau`). If the module is still loaded (Remove driver, before the restart), the row says to restart.
- Running kernel `uname -r`; whether `/sys/module/nvidia` exists; the loaded module's version (`/sys/module/nvidia/version`) against the user-space driver's version (from `nvidia-smi`, or the `libnvidia-ml.so.*` file name when `nvidia-smi` fails). A mismatch is the classic "driver/library version mismatch" after an upgrade without a reboot.
- For every installed kernel in `/lib/modules/*`: is there an `nvidia.ko*` (DKMS puts it in `updates/dkms/`)? An installed kernel without one means the GPU will be gone after rebooting into it. This catches the common Proxmox-kernel case (new `proxmox-kernel-*` installed, headers missing, DKMS build skipped).
- Which kernel flavour (Debian or Proxmox) and whether matching headers are installed (`dpkg-query`).
- Open or proprietary kernel module (`nvidia-kernel-open-dkms` vs `nvidia-kernel-dkms`, or the NVIDIA repo's `nvidia-open`), and where the packages come from (Debian archive or NVIDIA's repository), via `dpkg-query` and `apt-cache policy` output parsed into words.
- Secure Boot state from `/sys/firmware/efi/efivars/SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c` (last byte), without `mokutil`. If Secure Boot is on and the module is not loaded, say that the module probably is not signed with an enrolled key.
- `nvidiafb` or `nouveau` loaded: warn, since they fight the NVIDIA driver.
- Persistence daemon state (`systemctl is-active nvidia-persistenced`).

### 4.5 Notifications

Same mechanism as openmediavault-qnap: the engine module registers an event in System › Notification › Events (id `nvidiamanagement`, type "Hardware", title "NVIDIA GPU (temperature, errors, driver)"). Salt puts `notify: true` into the daemon's config only while OMV email is on and that event is ticked; the daemon then mails root with `/usr/sbin/sendmail -t` (argv, message on stdin), which OMV forwards to the configured address.

| Event | When | Repeat |
|-|-|-|
| High temperature | within a margin (default 5 °C) of the card's own temperature limit: newer drivers report the margin to T.Limit directly (`gpu_temp_tlimit`, 53 °C at idle on the test card); older drivers report an absolute slowdown temperature, so the warning is that minus the margin; otherwise a fixed 85 °C | once, then again only after it has been back below for 5 min |
| Xid error | any Xid in the kernel log; the mail says how serious it is, from NVIDIA's Xid catalogue: 13, 31 and 43 are usually a program's own fault; 48, 62, 63, 64, 79, 92, 95, 119, 120, 140, 143 mean the card needs a reset, a reboot or attention (119 and 120 are GSP errors, relevant with the open kernel modules) | first per code immediately, then at most one mail per code per hour with a count; at most 10 Xid mails an hour in total (known serious errors first), the rest wait and are counted |
| GPU lost | `nvidia-smi` fails while the module is loaded, or the GPU falls off the bus (Xid 79) | once until it recovers |
| Driver not built for the running kernel | module missing for `uname -r` | once per boot |
| Driver not built for an installed kernel | an installed kernel without `nvidia.ko` | once per kernel version, as a warning before the reboot |
| Version mismatch | loaded module ≠ user-space driver | once per boot |

The thresholds come from the card, not hard-coded, except the fallback. Built as: driver 620 no longer reports absolute slowdown or shutdown temperatures, only margins relative to T.Limit, so the plugin uses NVIDIA's own margin reading instead of deriving temperatures from it.

Mail path (built): postfix's `sendmail` needs its setgid `postdrop` helper, which the unprivileged daemon cannot run (`NoNewPrivileges`, read-only `/var`), and postfix does not listen on port 25 while OMV email is off. So the daemon writes each message as JSON into `/run/nvidiamgmtd/outbox/`, a `nvidiamgmt-notify.path` unit starts a root oneshot (`nvidiamgmtd send-mail`), and that helper builds the mail itself with fixed headers (`To: root`, a one-line subject) and calls `sendmail -i -- root`. It opens queued files with `O_NOFOLLOW`, accepts only small regular files, and always removes them. Notification state lives in `/var/lib/nvidiamgmtd` (DynamicUser `StateDirectory`) so the restart on every Apply does not mail again.

## 5. Data model

### 5.1 `conf.service.nvidiamanagement` (phase 1)

One non-iterable object at `.//services/nvidiamanagement`. Defaults only in the datamodel (house rule).

| Field | Type | Default | Meaning |
|-|-|-|-|
| `enable` | boolean | `true` | Run the monitoring daemon. On by default: a status plugin that shows nothing after install looks broken. It does not change the GPU. |
| `interval` | integer 5 to 60 | `10` | Seconds between readings. |
| `tempmargin` | integer 0 to 30 | `5` | Warn this many °C before the card's temperature limit. |
| `notifytemp` | boolean | `true` | Mail on high temperature. |
| `notifyxid` | boolean | `true` | Mail on Xid errors. |
| `notifydriver` | boolean | `true` | Mail on driver and kernel problems. |

### 5.2 Phase 2 additions (not built yet)

A `gpus` list inside the same object, keyed by GPU UUID (bus IDs change when cards move; UUIDs do not):

```json
"gpus": { "gpu": [ { "uuid": "GPU-…", "powerlimit": 0, "computemode": "default",
  "lockclocks": false, "lockgpumin": 0, "lockgpumax": 0, "ecc": "unchanged" } ] }
```

`powerlimit` 0 means "the card's default". Ranges are not in the datamodel because they differ per card: the RPC checks them against the live card (section 6). Persistence mode is not stored here: it is the `nvidia-persistenced` service, enabled or disabled through salt.

A confdb migration adds the `gpus` element when phase 2 ships, with a version bump (house rule).

## 6. RPC service `NvidiaManagement`

Every method checks the role first thing. **All methods are `OMV_ROLE_ADMINISTRATOR`.** Nothing is `OMV_ROLE_EVERYONE` or `OMV_ROLE_USER`: process names, PIDs and container names are per-process details, and even plain temperature is only useful on the admin dashboard. If someone later asks for a non-admin status widget, the only candidate is a separate `getPublicSummary` with load, memory and temperature and no processes; not planned.

Input rules for every method: params validated against an `rpc.nvidiamanagement.*` JSON schema; GPU references are UUIDs matched by `^GPU-[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$` **and** looked up in the live GPU list before use; numbers are integers checked against the card's live range; enums are enums. Commands are `\OMV\System\Process` argv arrays; anything that must pass through a shell uses `escapeshellarg()`. Nothing from params goes into a salt template except validated, typed config values.

### Phase 1

| Method | Params | Returns | Notes |
|-|-|-|-|
| `getSettings` | none | the config object | |
| `setSettings` | `rpc.nvidiamanagement.setsettings` | the config object | marks the module dirty; Apply runs salt |
| `getGpus` | none | `[{uuid, index, name, busid}]` | for selectors and tab titles |
| `getOverview` | none | rows `{gpu, reading, label, level, text, warn}`: one bar per reading and GPU (load, memory, temperature as a share of the card's limit, power as a share of its limit, encoder, decoder, fan) | Overview tab and the summary widget, drawn with the workbench's `progressBar` cell; `warn` turns the temperature bar to the warning colour exactly when a notification would be sent |
| `getGauges` | none | flat values for the first GPU: `load`, `memory` %, `temperature`, `power` %, `encoder`, `decoder` | dashboard gauges; `null` when no reading |
| `getLive` | none | rows `{gpu, name, load, memory, encoder, decoder, temperature, power}`, one per GPU; `memory` and `power` in %, `null` when no reading | dashboard live charts; `gpu` ("GPU 0") names the row for the chart's GPU selector |
| `getDetails` | none | rows `{gpu, group, property, value}`, `value` a `shapeShifter` cell (`progressBar` with text, or `placeholder`) | Details tab: identity, versions, clocks, PCIe link (current and capable, shown like the qnap Expansion tab), power and limits, throttle reasons in words, ECC, compute mode, fan |
| `getProcesses` | none | rows `{gpu, pid, program, file, container, project, memory, memorybar}` (`memorybar`: the program's share of the GPU memory as a `shapeShifter` bar) | Programs tab and widget; program name length-limited |
| `getHealth` | none | rows `{check, state, detail}` with `state` in ok/warning/error/info | Health tab (section 4.4) |
| `getEvents` | none | rows `{time, gpu, xid, meaning, text}` | recent Xid errors |

All the "get" methods read `status.json` and treat it as stale after 3 intervals (then the pages say "Monitoring is not running" instead of showing old numbers).

### Phase 2 (designed, not built)

| Method | Notes |
|-|-|
| `getGpuSettings {uuid}` | the stored settings plus the card's live ranges and capabilities: power min/max/default, supported compute modes, whether clocks can be locked, ECC supported, supported clocks list |
| `setGpuSettings {uuid, …}` | validates against the live ranges, stores, marks dirty; salt applies through a oneshot unit (`nvidiamgmt-apply.service`) that also runs at boot, because power limits and locked clocks do not survive a reboot |
| `setPersistence {enable}` | enables or disables `nvidia-persistenced` through salt; not `nvidia-smi -pm`, which NVIDIA calls legacy, plans to remove, and which does not survive a reboot |
| `resetGpu {uuid}` | background task; refuses while the GPU has processes or is the display; stops `nvidia-persistenced` around `nvidia-smi -r -i <uuid>` and starts it again |

### Phase 3 (designed, not built)

| Method | Notes |
|-|-|
| `getContainerSupport` | toolkit installed and from where, CDI spec present, lists every GPU, newer than the driver, Docker version and CDI on, Podman present |
| `getContainers` | each container: which GPUs it can use (from `docker inspect`: CDI devices, `DeviceRequests`, `--runtime nvidia`), compose project |
| `getComposeSnippet {uuids[]}` | the compose YAML for giving a container those GPUs, to copy |
| `refreshCdi` | runs `nvidia-ctk cdi generate --output=/etc/cdi/nvidia.yaml` (or restarts the refresh service) |

### Phase 4 (designed, not built)

| Method | Notes |
|-|-|
| `getDriver` | read-only, `{rows, caninstall, canremove}`: the cards (name from the PCI ID database, hardware ID), a link to NVIDIA's list of supported cards, what is installed and where from, what is in the way (in words) |
| `installDriver` | background task, no parameters; refuses if `getDriver` lists anything in the way; runs `nvidiamgmt-driver install` (section 9) |
| `removeDriver` | background task; only for a driver this plugin installed |

## 7. Pages and widgets

Navigation: **System › NVIDIA GPU** (`system.nvidiamanagement`, icon `mdi:expansion-card`), a navigation page with one page per item below (`/system/nvidiamanagement/overview` and so on), as OMV's own Storage section and the k8s plugin do. Not one tabs page: OMV draws every tab of a tabs page when it opens and keeps the hidden ones reloading, and a table that reloads while hidden measures its columns as zero wide. Switching to that tab then showed columns a few letters wide until its next reload. OMV's routed tabs would avoid it, but YAML routes cannot nest under a tabs page. Plain words throughout (house rule: no Linux knowledge needed in the UI).

| Page | Component | Content |
|-|-|-|
| Overview | datatable, reload 5 s | one bar per reading (from `getOverview`). OMV 8 has no page type that shows dashboard widgets, so bars in a datatable are the closest built-in way to a visual page. |
| Details | datatable, reload 5 s | GPU, group, property, value; the value is a `shapeShifter` cell, so readings with a level (load, memory used, temperature, fan, power drawn, clock speeds, video engines) are bars and the rest plain text. Groups: Card, Driver, Load, Memory, Temperature, Power, Clocks, PCIe link, Video engines, Throttling. Throttle reasons in words ("Idle", "Power limit", "Too hot", "Thermal slowdown (hardware)"). |
| Programs | datatable, reload 5 s | program, runs in (container, or "Host" with its service), compose project, GPU memory, GPU, PID |
| Health | datatable, reload 60 s | the checks of 4.4, each with a coloured state and a one-line fix in plain words |
| GPU errors | datatable, reload 30 s | recent Xid errors of this boot: time, GPU, number, kind, meaning, kernel message |
| Notifications | form | interval, the three notification switches, temperature margin with the card's thresholds shown read-only, and a link to System › Notification. |
| Settings | form | **phase 2** |
| Containers | datatable + form | **phase 3** |
| Driver | form with a table + buttons | **phase 4**: a table of each card's name and hardware ID, what is installed and from where, each kernel, anything in the way, and one row for each button that says whether it can work now and why; **Install driver**, **Remove driver** and **Supported cards** (NVIDIA's list) buttons (section 9). A form, not a datatable page: OMV switches table buttons on or off only from the selected rows, while form buttons follow the loaded data (`enabledConstraint` on `caninstall` and `canremove` from `getDriver`). It reloads every 3 s (see below) so the buttons follow an install or a remove; the server still refuses with the same rules. |

The Driver page reloads every 3 s (`getDriver` takes about 0.2 s, and only while the page is open). OMV's form page drops the buttons' first `enabledConstraint` update when the form also holds a table field (tested on OMV 8.8: without the table the buttons are right after 0.5 s; with it they change only at the first reload, and the order of the response keys does not matter). So the buttons are greyed out for up to 3 s after the page opens, then follow the data, including after an install or a remove.

Dashboard widgets (all `permissions.role: [admin]`, IDs new UUIDs that do not clash with nvidiastats):

- **NVIDIA GPU** (datatable): the bars of the Overview tab with short labels, from `getOverview`.
- **GPU load**, **GPU memory**, **GPU temperature** (gauges): from `getGauges`, first GPU; label "No reading" when null, like the qnap gauges. Scale 0 to 100 (a widget's scale is fixed in its YAML, so it cannot follow the card's limit).
- **NVIDIA GPU programs** (datatable): from `getProcesses`, showing the program file name only (`file`), because the card is narrow.
- **NVIDIA GPU activity (live)** and **NVIDIA GPU temperature (live)** (live charts): from `getLive`, one chart for the busiest (or hottest) GPU, with a GPU selector when there are several. Activity draws load, memory, encoder and decoder in % over 5 minutes; temperature draws °C over 10 minutes. They poll every 10 s, the daemon's default interval: a faster poll only repeats the same reading.

The widgets take their data from a `dataSource` key and the live charts use the `livechart` type. Both came with openmediavault 8.10.0, so the package depends on `openmediavault (>= 8.10.0)`. Widget IDs never change: the classic UI and Atrium UI store the user's chosen widgets by ID.

Untrusted text (process, container and project names, kernel messages) is shown only in columns with `cellTemplateName: text`, never inside a `cellTemplateConfig` template. A column without a cell template is not plain text on OMV 8: the grid's default cell binds the value as HTML through Angular's sanitizer, which removes scripts but keeps links and images (read in OMV 8.8's workbench bundle). So every column names a cell template, and `tests/test_workbench.py` checks it. The bar texts are built by the RPC from numbers only.

## 8. Phase 3: containers, and living with openmediavault-compose

### What compose does

openmediavault-compose's `30docker.sls` writes `/etc/docker/daemon.json` with salt `file.serialize` (data-root, storage driver, log options, live-restore) whenever a Docker storage folder is set, and restarts Docker when it changes. It writes the whole file: any key it does not know is removed on the next apply. `nvidia-ctk runtime configure --runtime=docker`, which most guides tell people to run, adds a `runtimes.nvidia` entry to that file; the next time compose applies, the entry is gone and every container with `runtime: nvidia` fails to start.

### Design: CDI first, never touch `daemon.json`

Docker Engine has CDI on by default since **28.2.0** (release notes: "CDI is now enabled by default", moby/moby#49963; the test NAS's 29.10.1 confirms it: CDI spec dirs listed, no `features` key). Since 29.2.0 Docker also serves `--gpus` requests through CDI when it can (moby#50228). Docker Compose accepts CDI names in `devices:` since v2.30.0 (the test NAS has v5.8.1). The Container Toolkit's `nvidia-cdi-refresh` path and service units (toolkit 1.18.0 and later) regenerate `/var/run/cdi/nvidia.yaml` at boot and when the toolkit or driver is installed or upgraded; they do not react to the driver being removed. NVIDIA's own docs say the runtime hook is not needed on machines that use CDI only. With those two, a container gets a GPU with no Docker configuration at all:

```yaml
services:
  jellyfin:
    devices:
      - nvidia.com/gpu=0        # or =all, or =GPU-<uuid>
```

So the plugin:

1. **Never writes `/etc/docker/daemon.json`**, and never runs `nvidia-ctk runtime configure`.
2. Checks and explains (Containers tab): toolkit installed, `nvidia-cdi-refresh.path` active, spec present and listing every GPU, spec newer than the driver, Docker version with CDI on. One button, "Refresh the GPU list for containers", regenerates the spec (the only write, and only into CDI's own directory).
3. Shows every container's GPU access, read from `docker inspect`.
4. Builds the compose snippet for chosen GPUs (by UUID, which survives moving cards), with the `NVIDIA_DRIVER_CAPABILITIES` users usually need for transcoding (`compute,video,utility`), to paste into compose's file editor. It does not edit compose files: compose owns them.
5. Flags containers that use `runtime: nvidia` while `daemon.json` has no such runtime, and says what to change.
6. Podman, which compose can use instead of Docker, reads the same CDI spec (`--device nvidia.com/gpu=0`), so the same snippet works.

`--gpus all` and compose's `deploy.resources.reservations.devices` with `driver: nvidia` keep working without `daemon.json` changes too: on Docker 29.2 and later through CDI, before that through the toolkit's prestart hook.

What this leaves out: `runtime: nvidia` and `default-runtime: nvidia`. `nvidia-ctk runtime configure --runtime=docker` adds `"runtimes": {"nvidia": ...}` to `daemon.json` (and `default-runtime` with `--nvidia-set-as-default`); it has no drop-in option for Docker (drop-ins are for containerd and CRI-O only). Some images' docs still ask for them. If that turns out to matter, the clean fix is in compose, not here: a compose option (or a hook other plugins can fill) that adds the `nvidia` runtime to the `daemon.json` compose writes. A question for Aaron (OMV-Extras) is drafted, kept outside the repository until the owner sends it.

### k3s via openmediavault-k8s (later)

k3s detects the NVIDIA runtime binaries at start and adds them to its containerd config, and since v1.28.5+k3s1 it creates RuntimeClasses for them (`nvidia`, `nvidia-experimental`, and since v1.28.15+k3s1 `nvidia-cdi`). Pods still need `runtimeClassName: nvidia` unless k3s's default runtime is changed. NVIDIA's device plugin can hand out GPUs through CDI (`deviceListStrategy: cdi-annotations` or `cdi-cri`). Plan: the plugin would check for a `RuntimeClass` named `nvidia` and the NVIDIA device plugin DaemonSet, explain how to add them through openmediavault-k8s, and show pod names for GPU processes via `crictl`. Coordinated with openmediavault-k8s's author, not done behind its back.

## 9. Phase 4: install the driver with one click

Owner decisions, 2026-12-06:

- Phase 4 installs the driver with one click, instead of only explaining how. It ships before any release: the plugin is not released until this works.
- **NVIDIA's own package source only.** Debian's driver is not offered: its series (550 in Debian 13) does not support the newest cards (RTX 50), and phase 3 needs NVIDIA's source for the container toolkit anyway.
- **Turing and newer cards only** (GTX 16, RTX 20 and later, and workstation cards from the T and RTX A series on). These all use NVIDIA's open kernel modules, so there is one install path, and the owner's test card is in this group. Older cards are not offered: NVIDIA is ending their support, and nobody here can test them.
- **The plugin installs; it does not manage.** After the install, the driver is an ordinary set of Debian packages: OMV's Update Management updates it like everything else, so a change to OMV's update process needs no change here. No apt hold, no update button.
- **NVIDIA owns its key.** The key comes from NVIDIA's `cuda-keyring` package, which NVIDIA updates through its own repository, not from a key shipped in this plugin.

The plugin package itself still ships no driver and downloads nothing when it is installed. Everything happens only when the owner clicks, and the result is the same as a careful install by hand following NVIDIA's guide.

### What the button does

1. **Show the cards, without judging them.** For every NVIDIA display device in `/sys/bus/pci/devices/*` (vendor `0x10de`, class `0x03xx`), the Driver tab shows its name from the PCI ID database (`lspci`; OMV already depends on `pciutils`), its hardware ID (`10de:xxxx`), and a link to the list NVIDIA keeps of the cards its open driver supports, with their hardware IDs: https://github.com/NVIDIA/open-gpu-kernel-modules#compatible-gpus (the address does not change between driver versions). One sentence explains that supported cards are GTX 16, RTX 20 and newer, and that NVIDIA's own tool checks the card when the owner clicks Install. The plugin makes no judgement of its own (owner decision 2026-12-06): NVIDIA's tool (step 4) is the only check.
2. **Check that installing is safe**, and stop with plain words if not:
   - a driver is already installed (any NVIDIA driver package, `cuda-keyring` or NVIDIA's repository already configured, or NVIDIA's `.run` installer: `nvidia-smi` or `nvidia-uninstall` exists with no package owning it);
   - apt or dpkg is busy, or OMV has unapplied changes;
   - not amd64;
   - the running kernel has no headers package available (for the Proxmox kernel this needs the Proxmox repository that OMV-Extras adds when it installs that kernel). Another installed kernel without headers is only a warning: Debian drops old kernels' headers from its mirrors, so refusing would block many systems; the Driver tab says the GPU will not work if the NAS starts with that kernel;
   - Secure Boot is on (below);
   - less than 3 GB free on the root file system (measured on Debian 13 with the Proxmox kernel: a 297 MB download and about 1.4 GB more in use after the install, so 3 GB leaves room for the download, the build and later kernels).
3. **Show the plan and ask once.** A confirm dialog in plain words: which card, that it adds NVIDIA's package source, that NVIDIA's tool checks the card first and that nothing stays on the NAS if the card is not supported, that it takes several minutes, and that a restart is needed at the end.
4. **Install as an OMV background task**, with its output in the task dialog, like OMV's own update dialog:
   - download `cuda-keyring_1.1-1_all.deb` from NVIDIA's documented address (`https://developer.download.nvidia.com/compute/cuda/repos/debian13/x86_64/`), check its SHA-256 against the value in the plugin's code, and install it. It installs NVIDIA's key (`/usr/share/keyrings/cuda-archive-keyring.gpg`) and the package source (`/etc/apt/sources.list.d/cuda-debian13-x86_64.list`, `signed-by` that key), and no apt pinning. It is in NVIDIA's repository itself, so NVIDIA keeps it up to date from then on. A checksum mismatch stops the install and changes nothing.
   - `apt-get update`, then install `nvidia-driver-assistant` (NVIDIA's tool that recommends a driver for the detected cards; 42 KB, needs only `python3` and `python3-apt`) and run it without `--install`. It reads NVIDIA's current list of cards (`supported-gpus.json`, shipped in the same package) and prints either the open kernel module flavour or the legacy one. Only "open" goes on. Anything else (the legacy flavour, no suitable driver, an error exit) stops the install: the plugin removes `nvidia-driver-assistant` and `cuda-keyring`, runs `apt-get update`, and the NAS is as it was before; the Driver tab shows NVIDIA's own words. The tool treats a card that is not on its list as new and recommends the open driver, so cards newer than the tool's list are not blocked;
   - then `apt-get install nvidia-driver-cuda nvidia-kernel-open-dkms`, NVIDIA's documented compute-only install. It includes everything a NAS needs: `nvidia-smi`, `nvidia-persistenced` (NVIDIA builds that package without turning its service on, and Debian ignores systemd presets, so the install runs `systemctl enable` itself, and `start` when a driver is already loaded; Remove driver runs `systemctl disable` before the purge), the video encode and decode libraries Plex and Jellyfin use (`libnvidia-encode1`, `libnvcuvid1`) and the GSP firmware. No desktop parts. Before installing, it runs the same install with `--simulate` to get the exact package list and to catch a missing dependency (NVIDIA's guide also enables Debian's `contrib` section; OMV's own sources include it, and the plugin does not edit Debian's sources: if it is missing, the plan says so);
   - install the headers metapackage for the kernel flavour (`linux-headers-amd64` for Debian kernels, `proxmox-default-headers` for the Proxmox kernel) plus the exact headers for every installed kernel, so the driver is rebuilt for every future kernel. Also `libdw1t64` when it is missing: Proxmox's headers run `gendwarfksyms` for every module build, which needs it, but they do not depend on it. Recommended packages are off (`APT::Install-Recommends=false`, as OMV sets it);
   - NVIDIA's `nvidia-kernel-support` already blacklists `nouveau` (`/etc/modprobe.d/nvidia.conf`); the plugin adds a blacklist file for `nvidiafb` only (it was loaded on the test NAS despite NVIDIA's packages), then runs `update-initramfs -u`;
   - check that DKMS built the module for every installed kernel; if one is missing, say which and stop before suggesting a restart.
5. **Restart when the owner says**, with OMV's own Reboot in the user menu (top right), which also waits for the NAS to come back; the plugin has no restart button of its own and never restarts by itself. After it, the Health tab confirms the driver is loaded and matches.

The task dialog for install and remove has no Stop button: stopping apt halfway can leave the package system broken. The helper runs on even if the browser is closed.

**Remove driver** undoes only what the plugin did: it removes NVIDIA's packages that it installed (recorded in `/var/lib/openmediavault-nvidiamanagement/driver.json`, `nvidia-driver-assistant` included), `cuda-keyring` (which takes NVIDIA's key and source with it) and its own blacklist file, runs `update-initramfs -u` and asks for a restart. General tools the install brought (dkms, compilers, kernel headers) stay, because other software (ZFS, for example) may use them. Before removing anything it asks apt what would go (`apt-get -s purge`) and stops if that includes any other package. A failed install, in contrast, removes everything it added, general tools included, so the NAS is as it was. It never removes a driver it did not install; for those the Driver tab only describes what is installed and where it came from.

**Removing the plugin** leaves the driver installed and working, with NVIDIA's package source in place, so it keeps getting updates through OMV like any other package. The plugin owns nothing that has to be cleaned up.

### Updates

- **Driver updates** come through OMV's Update Management, from NVIDIA's source. Since the 590 series NVIDIA's package names carry no series number, and OMV upgrades with `apt-get dist-upgrade` (`omv-upgrade` and the `Apt.upgrade` RPC), so the driver moves to each new series by itself. NVIDIA offers `nvidia-driver-pinning-<series>` packages to stay on one series; the plugin does not install one (owner decision: OMV owns updates).
- **NVIDIA's `dkms` replaces Debian's**: NVIDIA's repository carries a newer `dkms` (3.4.5 against Debian 13's 3.2.2), and its driver needs `dkms (>= 3.1.8)`. This is NVIDIA's documented setup; noted so it is not a surprise. After a driver update the GPU does not work until the NAS restarts (the new files are on disk, the old module is still loaded); the Health tab already shows this as a version mismatch with "restart the NAS".
- **Kernel updates**: the headers metapackage brings headers for each new kernel and DKMS rebuilds the driver. The Health tab checks every installed kernel and warns before a restart into one without a driver.
- **End of support for a card**: one day a new NVIDIA series will drop today's oldest supported cards (Turing). A normal update could then install a driver that does not work with that card. Every install by hand has the same risk; the Health tab shows a driver that does not load. Not handled further for now.

### Secure Boot

DKMS signs the module with its own key (`/var/lib/dkms/mok.key`), but that key must be enrolled with `mokutil --import` and then confirmed at the next boot on the NAS's own screen and keyboard (the MokManager screen), with a password chosen at import. A web page cannot do that step. So, when Secure Boot is on, the plugin stops before installing and explains the two ways on: turn Secure Boot off in the firmware, or install anyway and enrol the key at the console (with the exact steps). Staging the enrolment from the web UI is possible later, but only for owners who can reach the console, and it means handling a one-time password in the web UI, so it is not in the first version.

### How it is built

- RPC methods (section 6): `getDriver` (read-only: the cards with name and hardware ID, what is installed and where from, anything in the way, in words), `installDriver` and `removeDriver` (background tasks). None takes a parameter: packages, URL, checksum and file contents come from the plugin's code and the detected hardware, never from the browser.
- The work is done by a root helper, `/usr/sbin/nvidiamgmt-driver plan|install|remove`, started by engined with fixed arguments (each one through `escapeshellarg()`), so it can be unit-tested without OMV. It takes a lock, refuses to run twice, downloads only under `/var/cache/openmediavault-nvidiamanagement/` (0711 root): apt's downloader runs as the `_apt` user, so it gets a `mktemp -d` directory of its own; root then reads the file once (no links, regular files only), checks the SHA-256 of those bytes, and writes them into a second `mktemp -d` directory (0700 root), and `dpkg -i` installs only that copy, so nothing running as `_apt` can change what root installs. Both directories are removed afterwards, and writes its record to `/var/lib/openmediavault-nvidiamanagement/` (0700 root) only after a successful install.
- The monitoring daemon stays as it is: unprivileged, never changes anything.

### Limits to say plainly

- **Only GTX 16, RTX 20 and newer.** Older cards need a driver installed by hand; monitoring still works with it. The owner of an older card learns this from NVIDIA's tool after clicking Install, a minute or two later, and the plugin then undoes its changes.
- **Mixed cards**: NVIDIA's tool recommends the open driver if any card is unknown to it, even when another card is older. Rare on a NAS; the Driver tab lists every card so the owner can see it.
- **Secure Boot** needs the console once, or Secure Boot off.
- **A driver installed another way** (by hand, with the `.run` installer, or with `cuda-keyring` as on the test NAS) is left alone: the plugin shows it and does not install over it or remove it.
- **The Proxmox kernel** needs Proxmox's headers, from the repository OMV-Extras adds with that kernel; without it the plugin refuses rather than leaving a kernel with no driver.
- **Driver updates need a restart**, as with any driver; the Health tab says when.
- **Needs internet access** to NVIDIA's servers at the moment of the click.
- **A new `cuda-keyring` version** does not need a plugin update for existing installs (NVIDIA updates it through its source), but if NVIDIA removes the fixed version the plugin downloads, new installs fail with a clear message until the plugin is updated.
- **Cannot be tested on the test NAS without removing its existing driver** (section 13).

### OMV-Extras

Adding NVIDIA's package source from a plugin was the one part OMV-Extras might not have wanted: openmediavault-omvextrasorg already manages extra repositories (Docker, Proxmox kernel). Aaron took the plugin into OMV-Extras on 2026-12-08 as it is, with the plugin adding NVIDIA's package source itself. If he later prefers a switch in openmediavault-omvextrasorg, with this plugin only installing packages, the design still works: the helper only needs to know whether the repository is configured.

## 10. Honest limits (to say in the README and the UI)

- **No per-container VRAM limits** on GeForce or most workstation cards, as far as is known today. MIG is data-centre only (A100, H100 class; the test card reports MIG N/A). vGPU needs an NVIDIA licence. The Programs tab shows who uses how much; it cannot cap it. The one open door is MPS v3 memory partitioning (next point).
- **MPS memory limits**: two kinds exist, and NVIDIA's docs do not say whether either works on GeForce or RTX workstation cards. (1) The older per-client limit (`CUDA_MPS_PINNED_DEVICE_MEM_LIMIT`, Volta and newer) counts only CUDA allocations of programs connected to the MPS server. (2) New in CUDA 13.4, **MPS v3 memory partitioning** enforces soft and hard limits per cgroup v2 (the kernel's `dmem` controller on kernel 6.14 and later), set with `nvidia-smi memory-limits` or NVML, and is meant for containers. The test NAS has CUDA 13.5 and kernel 7.0, so this is worth testing: if it works on the RTX 2000 Ada, it would be the first real per-container VRAM cap on a non-data-centre card. Caveats either way: only one user may run an MPS server, NVIDIA recommends `EXCLUSIVE_PROCESS` compute mode with it, and it covers CUDA work, not the video engines. Not offered until tested on the card.
- **Fan control and overclocking**: the usual tools (`nvidia-settings` with Coolbits) need an X server; a headless NAS has none. NVML has `nvmlDeviceSetFanSpeed_v2` (driver 515 and later, Maxwell and newer, root only), which needs no X server on paper, but NVIDIA does not say it works headless on every card, and there are reports of `nvmlDeviceSetDefaultFanSpeed_v2` not handing control back. Not offered until tested on the card; if it is ever offered, the daemon must restore automatic control when it stops or crashes.
- **Clock offsets (overclocking)**: out of scope. Locking clocks to a range is different and only offered where the card supports it.
- **ECC**: only on cards that report it; changing it needs a reboot (shown as "pending").
- **Power limit**: within the card's own min and max only; reapplied at boot because the driver forgets it.
- **One reading per interval**: short spikes between readings are not seen.

## 11. Security

From day one, per the owner's standard:

- Every RPC method: explicit `validateMethodContext` with `OMV_ROLE_ADMINISTRATOR`. No `OMV_ROLE_EVERYONE`.
- Every method that reads per-process details or changes anything is admin-only (all of them are).
- No user input reaches a shell or a template unescaped: argv arrays for every command, schema validation plus allow-list lookup for GPU references, typed config values only in salt.
- The daemon runs unprivileged with systemd hardening; the only root code paths are engined (RPC) and salt.
- File modes: `/etc/nvidiamgmtd/nvidiamgmtd.json` 0644 root (no secrets in it); `/run/nvidiamgmtd/` 0700 and `status.json` 0600, owned by the daemon's dynamic user (it holds process names and PIDs); phase 3 CDI spec 0644 root.
- No `/tmp`: atomic writes inside the daemon's own runtime directory; engined background tasks use OMV's own `execBgProc` files.
- Untrusted strings (process names, container names, kernel log text) are length-limited, stripped of control characters, and shown only as plain text: in `text` cells, never in a column without a cell template (section 7).
- Kernel log lines are matched with a regex anchored at the start of the message (`NVRM: Xid`, `NVRM: GPU at`), because other kernel lines can quote text a user chose (a file name, a mount option); nothing from them is executed or used as a path. The bus-to-UUID map is capped.
- PHP linted with `php -l` on the test NAS for every file; Python with `python3 -m py_compile` and the unit tests.

## 12. Things to verify before promising them

| Item | Status |
|-|-|
| Docker version that turns CDI on by default | **28.2.0** (release notes, moby#49963) |
| Where `nvidia-container-toolkit` comes from on Debian 13 | **Not in Debian at all** (no package or source in any suite). Only NVIDIA's repositories: `nvidia.github.io/libnvidia-container` and the CUDA repository for Debian 13 (which the test NAS uses). |
| Fan speed through NVML without X on driver 620 | API exists (R515+); headless on this card unverified. Test with the owner's OK (it changes the hardware) and restore automatic control afterwards. |
| MPS memory limits (per-client, and v3 per-cgroup) on the RTX 2000 Ada | Documented for Volta+ and CUDA 13.4+; consumer and workstation support unverified. Test with the owner's OK (starts the MPS daemon, changes compute mode). |
| `nvidia-smi` as a non-root user lists all GPU processes | to test in phase 1 (needs a GPU workload running) |
| Phase 4 packages (checked 2026-12-06) | NVIDIA's driver installation guide (Debian, series 620): compute-only is `nvidia-driver-cuda nvidia-kernel-open-dkms`. Its dependencies in the repository's package index include `libnvidia-encode1`, `libnvcuvid1`, `nvidia-persistenced`, and `firmware-nvidia-gsp`; `nvidia-driver-cuda` provides `nvidia-smi`. Since 620 the proprietary modules are gone (`nvidia-kernel-dkms` is a transitional package to the open one). Still to do: the install on a clean Debian 13 system. |
| Phase 4 `cuda-keyring` (checked 2026-12-06) | version 1.1-1, 4182 bytes, SHA-256 `d0d4ef986a44400f9db33c600ef33a985175e7cc63d805a10e1839c7a1e78f5f` (read over HTTPS from the repository's package index; confirmed 2026-12-07 against NVIDIA's signed index with `apt-cache show cuda-keyring` after `apt-get update`). Installs the key and the source file only, no pinning (read on the test NAS). Key 8793F200 (2025). |
| Phase 4 card check | NVIDIA's `nvidia-driver-assistant` (Debian 13 repository: 0.68.70.10-1, 42 KB, depends on `python3` and `python3-apt`; MIT). Its source on GitHub (2024, older than the package) recommends `open` or `closed` from the `kernelopen` feature in `supported-gpus.json`, treats an unknown card as `open`, prints "...the open kernel module flavour" or "...the legacy kernel module flavour", and exits 1 when it finds no suitable driver or an unsupported distribution. No machine-readable output, so the plugin reads that line. Confirmed 2026-12-07 on Debian 13 with an RTX 2000E Ada: "Please copy and paste the following command to install the open kernel module flavour:", exit code 0; pinned in `tests/test_nvidiamgmt_driver.py`. The plugin itself ships no card list. |
| Phase 4 series moves | confirmed: series 590, 595, 610, 615 and 620 are all in the Debian 13 repository under the same package names; OMV upgrades with `dist-upgrade`. |
| End of support | NVIDIA (2025-07-01): series 580 is the last for Maxwell, Pascal and Volta. No end date announced for Turing. Blackwell and later work only with the open modules. |
| Secure Boot on Debian | NVIDIA's guide has no Debian steps; Debian's wiki: DKMS key in `/var/lib/dkms/mok.key` and `mok.pub`, `mokutil --import /var/lib/dkms/mok.pub` with a one-time password, then confirm on screen at the next boot. |
| Locked clocks supported on the test card | `-lgc` is Volta+, `-lmc` Ampere+, both root and lost at reboot; `-ac` (application clocks) is deprecated, so not used. Setting is phase 2, with the owner's OK. |

## 13. Test plan on the test NAS

The test NAS is shared with another session that is migrating it; check its state before every step. All commands go through the existing terminal tab, never a new SSH connection.

**Read-only (no OK needed):**

1. State check: OMV version, `lspci` for the card, `nvidia-smi -L`, loaded modules, DKMS status (done 2026-12-04, section 3).
2. Capture fixtures: `nvidia-smi -q -x` output (idle), saved into `tests/fixtures/` with the UUID, serial and bus ID replaced. Later a second one under load.
3. `nvidia-smi -q -x` as a non-root user (`runuser -u nobody -- nvidia-smi -q -x`), compare with root's.
4. `journalctl -k` reads for Xid format (none so far, so the parser is unit-tested with synthetic lines from NVIDIA's documented format).
5. `php -l` on every PHP file (needs the files on the NAS, so after step 6 is approved, or by piping a file into `php -l` from the tab).

**Needs the owner's OK each time:**

6. Install the plugin `.deb` (`make deploy`), which creates the confdb entry, runs salt and starts the daemon.
7. Start a short GPU workload to see processes and the container mapping: e.g. a CUDA sample container with `--device nvidia.com/gpu=0` for 60 s, and a Jellyfin transcode if one exists. Checks: process listed, container name and compose project right, VRAM right, encoder load shown.
8. Notifications: raise the temperature margin so the current temperature triggers a mail, then put it back. For Xid mails, write one clearly marked synthetic line into the kernel log as root (`/dev/kmsg`, text `NVRM: Xid (PCI:<bus>): 13, plugin test`), which leaves a fake error in that boot's log, so only with explicit OK.
9. Phase 2 only: power limit set to the minimum and back, compute mode change and back, persistence off and on, GPU reset with nothing running.
10. Uninstall and purge: daemon gone, config gone, no files left in `/etc`, `/run`.
11. Phase 4 only: the test NAS already has a driver from `cuda-keyring`, so the button refuses there (that refusal is itself a test). A real install needs either a NAS with an NVIDIA card and no driver, or the owner's OK to remove the test NAS's driver and let the plugin install it again, then check transcoding, the Health tab after the reboot, and **Remove driver**. Each step only with the owner's OK; it takes the GPU away from the test NAS for a while.

**UI checks** (real OMV UI screenshots only, light theme, personal data blurred): every tab with the GPU idle and under load, the dashboard widgets, a non-admin user seeing none of it.

**Unit tests** (`make test`, no GPU needed): XML parsing against the fixtures (including `N/A` fields, multiple GPUs, old and new version tags), cgroup parsing for each runtime, Xid line parsing, notification repeat rules with a fake clock, driver/kernel check against a fake `/lib/modules` tree.

## 14. Phase 1 build order (small commits)

1. Repository skeleton: LICENSE (GPL-3), README stub, AGENTS.md and CLAUDE.md with the house rules, Makefile, `debian/`.
2. Daemon: XML parser and fixtures, with tests.
3. Daemon: cgroup → container, with tests.
4. Daemon: Xid follower and driver/kernel check, with tests.
5. Daemon: main loop, status file, notifications; systemd unit.
6. Datamodel, confdb create script, salt state.
7. RPC service and engine module.
8. Workbench: navigation, tabs page, Status, Programs, Health, GPU errors, Notifications.
9. Dashboard widgets.
10. Docs: README with the honest limits, install steps.

## 15. Open questions for the owner

1. Package name `openmediavault-nvidiamanagement` (from the repo name). OK, or something shorter such as `openmediavault-nvidia`?
2. nvidiastats: OK to propose working together, and to skip history graphs in phase 1?
3. Daemon unprivileged (`DynamicUser`), falling back to root only if process visibility needs it: OK?
4. Menu place: System › NVIDIA GPU, or under Diagnostics?
5. Monitoring on by default after install (`enable: true`)?
6. Phase 4 source: answered 2026-12-06, NVIDIA's source only (section 9).
7. Phase order: answered 2026-12-06, phase 4 is built next, and nothing is released until it ships.
