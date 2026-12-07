# Testing the driver install

How to test **Install driver** and **Remove driver** (design section 9) on real hardware before a release. The unit tests (`tests/test_nvidiamgmt_driver.py`) cover the logic with a fake system; these tests cover what only a real system shows: NVIDIA's package names and output, the download, the DKMS build, and the boot files.

Every step that changes the test NAS needs the owner's OK first (AGENTS.md rule 7).

## Why not a virtual machine without a GPU

The helper stops at once with "no card" when it finds no NVIDIA card, so the install never starts. A virtual machine with the card passed through would work, but on the reference test NAS the card is in use by the host. A container on the NAS sees the real card in `/sys` and `lspci`, yet has its own packages, so the host's driver is not touched.

## Stage 1: a throwaway container on the test NAS

Tests the helper's whole install and remove on the real card and the real running kernel, without touching the host's packages, driver or boot files. It does not test OMV's web UI, a restart, or loading the driver: a container cannot load kernel modules, and its `/boot` is empty.

What changes on the NAS: one `debian:trixie` image and one container named `nvtest-driver`, both removed at the end; about 3 GB of disk and some CPU for the DKMS build while it runs. The container has no extra privileges, no GPU access (`--gpus`) and no host folders.

1. **Start it.** `docker run -d --name nvtest-driver debian:trixie sleep infinity`.
2. **Make it look like an OMV NAS.** Install `python3 python3-apt pciutils ca-certificates initramfs-tools`. If the host runs a Proxmox kernel, copy the host's Proxmox package source and its key into the container, so that `proxmox-headers-<kernel>` can be installed. Copy `/usr/sbin/nvidiamgmt-driver` from the host into the container.
3. **Plan.** `nvidiamgmt-driver plan`. Expected: state `none`, the card with its name and hardware ID, the running kernel with headers `available`, no blockers.
4. **Install.** `nvidiamgmt-driver install`. Expected: exit code 0, `complete` in the record, `nvidia.ko` built for the running kernel, the nvidiafb blacklist written. Write down:
   - NVIDIA's assistant: its exact output and exit code (pin them in a unit test);
   - the `cuda-keyring` SHA256 in NVIDIA's signed package index (`apt-cache show cuda-keyring`), compared with `KEYRING_SHA256` in the helper;
   - how long it took, how much it downloaded, and the disk space used before and after (the 3 GB minimum is a guess);
   - anything the packages' scripts print about systemd or the boot files (expected in a container, but read it).
5. **Plan again.** Expected: state `ours`, the running kernel's module `true`, blocker `installed`.
6. **Remove.** `nvidiamgmt-driver remove`. Expected: exit code 0. NVIDIA's packages, `cuda-keyring` and NVIDIA's package source are gone; `dkms`, the headers and the other packages from step 2 stay; the record is gone. Compare `dpkg -l` with the list from before step 4.
7. **Undo after a refusal.** Install again, with `nvidia-driver-assistant` replaced (`dpkg-divert`) by a script that prints the "legacy" recommendation. Expected: exit code 3, and `dpkg -l` the same as before the install, apart from the assistant's own diversion.
8. **Clean up.** `docker rm -f nvtest-driver`, then `docker rmi debian:trixie` if no other container uses it.

Any difference from "Expected" is a bug to fix (with a unit test) before stage 2.

## Stage 2: the real install on the test NAS

Tests everything together: the web UI, the task dialog, the restart, the driver loading, and the GPU in containers. Needs a time window: the GPU is gone from the moment the old driver is removed until the restart after the install, and the NAS restarts twice.

1. **Write down the starting point.** The NVIDIA, CUDA and container-toolkit packages with versions (`dpkg -l`), `dkms status`, `/etc/modprobe.d/`, NVIDIA's package source and key, the container toolkit's CDI files, and which containers use the GPU. If the NAS has a standby system disk, check that its copy is recent: it is the fastest way back.
2. **Stop the containers that use the GPU.**
3. **Remove the driver that was installed by hand.** Purge NVIDIA's driver packages and `cuda-keyring`, and remove NVIDIA's package source. Keep `dkms`, the kernel headers and the container toolkit. Restart the NAS.
4. **Check the Driver tab.** Expected: "Not installed", the "Install driver" row says "Ready", every kernel has its headers, nothing in the way.
5. **Click Install driver.** Watch the task dialog to the end. Expected: the same steps as stage 1, ending with "Done. Restart the NAS to start using the driver."
6. **Restart** with OMV's own Reboot (user menu, top right).
7. **Check.** `nvidia-smi` shows the card and the new driver version; the Driver tab says "Installed by this plugin"; the Overview, Health and dashboard widgets work; start the GPU containers and check that each sees the GPU (the container toolkit's CDI files may need a refresh after a driver change).
8. **Optional: Remove driver, then Install driver again.** Tests the remove path on the real system. Needs another two restarts.

**If the install fails:** the plugin undoes its changes, so the NAS has no NVIDIA driver. Put back the packages from step 1 by hand (NVIDIA's package source, then the same package names), or restore the standby system disk. Then restart.
