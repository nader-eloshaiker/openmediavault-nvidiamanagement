# Testing the driver install

How to test **Install driver** and **Remove driver** (design section 9) on real hardware before a release. The unit tests (`tests/test_nvidiamgmt_driver.py`) cover the logic with a fake system; these tests cover what only a real system shows: NVIDIA's package names and output, the download, the DKMS build, and the boot files.

Every step that changes the test NAS needs the owner's OK first (AGENTS.md rule 7).

## Why not a virtual machine without a GPU

The helper stops at once with "no card" when it finds no NVIDIA card, so the install never starts. A virtual machine with the card passed through would work, but on the reference test NAS the card is in use by the host. A container on the NAS sees the real card in `/sys` and `lspci`, yet has its own packages, so the host's driver is not touched.

## Stage 1: a throwaway container on the test NAS

Tests the helper's whole install and remove on the real card and the real running kernel, without touching the host's packages, driver or boot files. It does not test OMV's web UI, a restart, or loading the driver: a container cannot load kernel modules, and its `/boot` is empty.

What changes on the NAS: one `debian:trixie` image (if it is not there already) and one container named `nvtest-driver`, both removed at the end; about 3 GB of disk and some CPU for the DKMS build while it runs. The container has no extra privileges, no GPU access (`--gpus`) and no host folders.

1. **Start it.** `docker run -d --name nvtest-driver debian:trixie sleep infinity`.
2. **Make it look like an OMV NAS.** Copy OMV's apt settings that turn recommended packages off (`/etc/apt/apt.conf.d/99openmediavault-norecommends`) from the host, then install `python3 python3-apt pciutils ca-certificates initramfs-tools`. If the host runs a Proxmox kernel, copy the host's Proxmox package source and its key into the container, so that `proxmox-headers-<kernel>` can be installed. Copy `/usr/sbin/nvidiamgmt-driver` and `/usr/sbin/nvidiamgmtd` (the helper uses the daemon's code) into the container. Save the package list (`dpkg-query -W`) for step 6.
3. **Plan.** `nvidiamgmt-driver plan`. Expected: state `none`, the card with its name and hardware ID, the running kernel with headers `available`, no blockers.
4. **Install.** `nvidiamgmt-driver install`. Expected: exit code 0, `complete` in the record, `nvidia.ko` built for the running kernel, the nvidiafb blacklist written. Write down:
   - NVIDIA's assistant: its exact output and exit code (pin them in a unit test);
   - the `cuda-keyring` SHA256 in NVIDIA's signed package index (`apt-cache show cuda-keyring`), compared with `KEYRING_SHA256` in the helper;
   - how long it took, how much it downloaded, and the disk space used before and after (the 3 GB minimum is a guess);
   - anything the packages' scripts print about systemd or the boot files (expected in a container, but read it).
5. **Plan again.** Expected: state `ours`, the running kernel's module `true`, blocker `installed`.
6. **Remove.** `nvidiamgmt-driver remove`. Expected: exit code 0. NVIDIA's packages, `cuda-keyring` and NVIDIA's package source are gone; `dkms`, the headers and the other packages from step 2 stay; the record is gone. Compare `dpkg -l` with the list from before step 4.
7. **Undo after a refusal.** Install again, with `nvidia-driver-assistant` replaced (`dpkg-divert`) by a script that prints the "legacy" recommendation. Expected: exit code 3, and `dpkg -l` the same as before the install, apart from the assistant's own diversion.
8. **Clean up.** `docker rm -f nvtest-driver`, then `docker rmi debian:trixie` if it was pulled for this test.

Any difference from "Expected" is a bug to fix (with a unit test) before stage 2.

### Results, 2026-12-07 (OMV 8.8, Proxmox kernel 7.0.14-32, RTX 2000E Ada, driver 620.70.10)

- First run: the driver did not build. Proxmox's headers need `libdw1t64`, which they do not depend on, and the container (like a fresh NAS) did not have it. The undo then stopped halfway at `sudo`, which the install had pulled in as a recommended package. Both fixed in the helper, with tests.
- Second run: install exit code 0 in 2.5 minutes, 297 MB downloaded, about 1.4 GB more disk in use; `nvidia.ko` and the other modules built for the running kernel; plan state `ours`. NVIDIA's assistant printed the open flavour with exit code 0. The `cuda-keyring` SHA256 in NVIDIA's signed index matches the helper.
- Remove: exit code 0; all NVIDIA packages, the package source and the blacklist file gone; 69 general packages stayed; no broken packages.
- Refusal ("legacy" from a stand-in assistant): exit code 3, package list exactly as before, package source gone.

## Stage 2: the real install on the test NAS

Tests everything together: the web UI, the task dialog, the restart, the driver loading, and the GPU in containers. Needs a time window: the GPU is gone from the moment the old driver is removed until the restart after the install, and the NAS restarts twice.

1. **Write down the starting point.** The NVIDIA, CUDA and container-toolkit packages with versions (`dpkg -l`), `dkms status`, `/etc/modprobe.d/`, NVIDIA's package source and key, the container toolkit's CDI files, and which containers use the GPU. If the NAS has a standby system disk, check that its copy is recent: it is the fastest way back.
2. **Stop the containers that use the GPU.**
3. **Remove the driver that was installed by hand.** Purge NVIDIA's driver packages and `cuda-keyring`, and remove NVIDIA's package source. Keep `dkms`, the kernel headers and the container toolkit. Restart the NAS.
4. **Check the Driver page.** Expected: "Not installed", the "Install driver" row says "Ready", every kernel has its headers, nothing in the way.
5. **Click Install driver.** Watch the task dialog to the end. Expected: the same steps as stage 1, ending with "Done. Restart the NAS to start using the driver."
6. **Restart** with OMV's own Reboot (user menu, top right).
7. **Check.** `nvidia-smi` shows the card and the new driver version; the Driver page says "Installed by this plugin"; the Overview, Health and dashboard widgets work; start the GPU containers and check that each sees the GPU (the container toolkit's CDI files may need a refresh after a driver change).
8. **Optional: Remove driver, then Install driver again.** Tests the remove path on the real system. Needs another two restarts.

### Results, 2026-12-07 (same NAS, driver 620.70.10)

The buttons' RPC calls (`installDriver`, `removeDriver`, `System.reboot`) were run with `omv-rpc -u admin` from the shell, so the task dialog itself was not watched; the calls, checks and helper are the same.

- Starting point: the driver installed by hand from NVIDIA's package source. Purging its 52 packages and `cuda-keyring` kept the container toolkit, `dkms` and the headers. After the restart the card used `nouveau`, as on a NAS that never had the driver. Driver page: "Not installed", Install driver "Ready", every kernel's build files installed.
- Install: no error in 7 min 40 s; the driver built for all three installed kernels (two Proxmox 7.0 and one 6.17). After OMV's Reboot: `nvidia` loaded, `nouveau` and `nvidiafb` not loaded, same driver version, every Health check ok, Overview and gauges working. The four GPU containers saw the card; Ollama found CUDA; NVENC (H.264, HEVC) and NVDEC worked in a container. The container toolkit's CDI file was rebuilt at boot without help.
- Remove: no error in 2 minutes; only the container toolkit was left of NVIDIA's packages, with the package source, blacklist file and record gone. After the restart the card was back on `nouveau`.
- Install again: no error in 7 min 40 s; after the restart everything worked as after the first install.
- Plex after the install: a 4K HDR HEVC film transcoded on the GPU (NVDEC, `scale_cuda`, NVENC). HDR to SDR tone mapping with Plex's own transcoder on 30 s of that film worked both ways Plex offers, `tonemap_cuda` (3.4 times real time) and `tonemap_opencl` (6.7 times), so the plugin's compute driver (`nvidia-driver-cuda`, without NVIDIA's OpenGL and Vulkan libraries) is enough for Plex. Browsers that can show HDR get HDR and no tone mapping, so the test used the transcoder directly.
- Found and fixed: with no driver installed, the Health page showed three failures with the wrong advice (install the kernel headers, block `nouveau`), and the Driver page said "Not installed" while a removed driver was still loaded. Both now say what to do in plain words.

### Results, 2026-12-08: the buttons in the web interface

Remove driver, then Install driver, clicked on System › NVIDIA GPU › Driver, with no restart in between (the same driver version stayed loaded the whole time).

- Both confirmation dialogs and both progress windows worked: the output streamed live, the Close button stayed greyed out until the end, and the last line was the "Done. Restart the NAS…" message. Remove took about 2 minutes, Install about 8.
- The page's buttons followed the state within 3 seconds, even while a progress window was open.
- After the install, without a restart, `nvidia-smi` and the GPU containers (Plex, Ollama) worked, and all 33 containers kept running.
- Found and fixed: the Health page still said "no driver module" for every kernel, because the monitor checked the driver only every 10 minutes. It now checks again as soon as packages change.
- Found and fixed: `nvidia-persistenced` was off after the install, so Health warned about persistence mode. NVIDIA's package does not turn its own service on; the install now does, and Remove driver turns it off.

### Results, 2026-12-19: 8.0.1 on OMV 8.9.3

Plugin 8.0.1 from the GitHub release, OMV 8.9.3, Proxmox kernel 7.0.14-35, driver 620.70.10. Remove driver, then Install driver, clicked on the Driver page, with no restart in between. The first real run of the helper's security changes: the `cuda-keyring` download with a checksum, the lock file in `/run`, and the clean command environment.

- Remove: about 2 minutes, ending with "Done. Restart the NAS…". Only the container toolkit was left of NVIDIA's packages; the package source, record and blacklist file were gone; `dkms` and the headers stayed; `dpkg --audit` found nothing. The Driver page then said "Not installed", Install driver "Ready", and every kernel "No driver yet. The files to build it are installed."
- Install: 7 minutes. `cuda-keyring` came through `apt-helper download-file` with its SHA256 checked, then `dpkg -i`. The driver built for both kernels that can boot; the record says complete; `nvidia-persistenced` on; the blacklist file back. Without a restart: `nvidia-smi`, every Health check good, the Overview gauges working, the four GPU containers saw the card, and all 33 containers kept running.
- Seen: DKMS also built the driver for a kernel whose headers package stayed behind after the kernel itself was removed. DKMS builds for every kernel with headers; the Driver page lists only the kernels that can boot, which is right. Purging the leftover headers package avoids the extra build.
- Seen: OMV 8.9's task window stopped following the output partway through the install, although the whole output, with the "Done" line, was there when scrolled. The window is OMV's own; the Remove window followed to the end.

**If the install fails:** the plugin undoes its changes, so the NAS has no NVIDIA driver. Put back the packages from step 1 by hand (NVIDIA's package source, then the same package names), or restore the standby system disk. Then restart.
