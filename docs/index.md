---
title: NVIDIA GPU management for OpenMediaVault
description: >-
  See what your NVIDIA card is doing in OpenMediaVault 8: load, memory,
  temperature and the programs and containers using it. Install NVIDIA's
  driver with one click, and get an email when something goes wrong.
image: /images/banner.png
---

[OpenMediaVault](https://www.openmediavault.org/) (OMV) has no page for an
NVIDIA graphics card. If you use one in your NAS for Plex or Jellyfin
transcoding, for AI models or for other GPU work, you find out what it is
doing with `nvidia-smi` in a shell. You find out that the driver broke
after a kernel update when your media server stops using the GPU.

This free plugin adds **System › NVIDIA GPU** to the OMV web interface:

- ✅ **See the card at a glance**: load, memory, temperature, power, the
  video encoder and decoder (NVENC and NVDEC) and the fan, as bars that
  refresh every few seconds. Short bursts, such as a transcode, still
  show.
- ✅ **See who uses the GPU**: every program using it, how much GPU
  memory it takes, and the Docker, Podman or Kubernetes container it runs
  in, with its compose project.
- ✅ **Know the driver will still work after the next restart**: checks
  that the driver is loaded, that it matches the installed version, and
  that it is built for the running kernel and for every other installed
  kernel. It also checks for Secure Boot and conflicting drivers, and
  says what to do.
- ✅ **Install NVIDIA's driver with one click**, from NVIDIA's own package
  source, for GTX 16, RTX 20 and newer cards. Remove it again with one
  click.
- ✅ **Get an email** when the card gets close to its temperature limit,
  reports an error, stops answering or loses its driver.
- ✅ **Dashboard widgets** for the same bars, the programs using the GPU,
  and gauges for load, memory and temperature.

![System › NVIDIA GPU › Overview: load, memory, temperature, power, video encoder and decoder, and fan as bars](images/overview.jpg)

![System › NVIDIA GPU › Programs: each program using the GPU, its container, compose project and GPU memory](images/programs.jpg)

It works with any NVIDIA card the driver supports, in any NAS or PC that
runs OpenMediaVault 8.

## Install

The plugin is not in omv-extras yet. Install it from the `.deb` file:

1. Download `openmediavault-nvidiamanagement_<version>_all.deb` from the
   [latest release](https://github.com/nader-eloshaiker/openmediavault-nvidiamanagement/releases/latest).
2. Copy it to the NAS, and as root, in the same folder, run
   `apt install ./openmediavault-nvidiamanagement_<version>_all.deb`.
3. Reload the OMV web interface in your browser, then open
   **System › NVIDIA GPU**.
4. If no driver is installed, open the **Driver** page and click
   **Install driver**. Restart the NAS when it says so.
5. To get email, turn on email in **System › Notification › Settings**
   and tick **NVIDIA GPU** in **System › Notification › Events**.

To check the download first, also get `SHA256SUMS` from the release and
run `sha256sum -c --ignore-missing SHA256SUMS` in the same folder. With
the GitHub CLI,
`gh attestation verify openmediavault-nvidiamanagement_<version>_all.deb --repo nader-eloshaiker/openmediavault-nvidiamanagement`
also checks that the file was built from this project's source.

Without a card or a driver, the plugin does no harm: its pages say what
is missing.

![System › NVIDIA GPU › Driver: the driver check, with Install driver greyed out because this plugin already installed the driver](images/driver.jpg)

## What it cannot do

The NVIDIA driver allows less on a NAS without a screen than on a
desktop:

- **No GPU memory limit per container** on GeForce and most workstation
  cards. NVIDIA only offers that on data-centre cards (MIG) or with a
  paid vGPU licence. The Programs page shows who uses how much; it cannot
  set a limit.
- **No fan control and no overclocking.** NVIDIA's tools for these need a
  desktop (an X server), which a NAS does not run.
- **Readings every few seconds** (5 to 60, your choice), and **no history
  graphs** yet.

## Common questions

### How do I install the NVIDIA driver on OpenMediaVault 8?

Install this plugin, open **System › NVIDIA GPU › Driver** and click
**Install driver**. It adds NVIDIA's package source, asks NVIDIA's own
tool which driver suits your card, installs the driver for every
installed kernel and asks you to restart. The NAS needs internet access.
This works for GTX 16, RTX 20 and newer cards; older cards need a driver
installed by hand. If NVIDIA's tool says the card is not supported, the
plugin undoes its changes. If Secure Boot is on, it stops first and
explains your choices.

### Why does my GPU disappear after a kernel update?

The NVIDIA driver is built for each kernel. If a new kernel arrives
without its headers, or the build fails, the driver is missing for that
kernel, and after a restart into it the card is gone. The **Health**
page checks every installed kernel, not only the running one, and warns
you (by email too) before you restart into a kernel without a driver.

![System › NVIDIA GPU › Health: driver and kernel checks, all good](images/health.jpg)

### Which program or container is using my GPU?

The **Programs** page lists every program using the GPU, how much GPU
memory it uses, and the Docker, Podman or Kubernetes container it runs
in, with its compose project. A dashboard widget shows the same list.

### Can I see whether Plex or Jellyfin is transcoding on the GPU?

Yes. The **Overview** page shows the load of the video encoder and
decoder (NVENC and NVDEC), with the peak of the last few seconds, so a
short transcode still shows. The **Programs** page shows the media
server's process and its container while it uses the card.

### What is an Xid error?

An error number that the NVIDIA driver writes to the kernel log. The
**GPU errors** page lists each one since the last start with what it
means. Some, such as 13, 31 and 43, are usually the program's own fault.
Others, such as 79 (the card fell off the bus), mean the card needs a
reset or a restart. The plugin emails you about them.

### Does it give Docker containers access to the GPU?

Not yet. It shows which containers use the GPU. Giving a container the
GPU (the NVIDIA Container Toolkit) is still set up by hand; a later
version may help with it.

### Does it change my GPU's settings?

No. The part that reads the card runs as an unprivileged user, with no
network access, and never changes a GPU setting. Only **Install driver**
and **Remove driver** change the system, and only when you click them.
Every page is for administrators only.

### Which versions of OpenMediaVault does it work with?

OpenMediaVault 8.

### Is this plugin made by NVIDIA?

No. It is an independent, free plugin. It is not made, endorsed or
supported by NVIDIA. NVIDIA is a trademark of NVIDIA Corporation.

### I run OpenMediaVault on a QNAP. Is there a plugin for its fans and lights?

Yes: [openmediavault-qnap](https://nader-eloshaiker.github.io/openmediavault-qnap/)
adds quiet fan control, working status and disk LEDs, and buttons on
QNAP NAS models. It works alongside this plugin.

## License

Free and open source, GPL-3.0-or-later.
[Source on GitHub](https://github.com/nader-eloshaiker/openmediavault-nvidiamanagement).
