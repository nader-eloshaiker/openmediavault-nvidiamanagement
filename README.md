# openmediavault-nvidiamanagement

**[🌐 Project website](https://nader-eloshaiker.github.io/openmediavault-nvidiamanagement/)** ·
[⬇️ Download](https://github.com/nader-eloshaiker/openmediavault-nvidiamanagement/releases/latest) ·
[🐞 Report a problem](https://github.com/nader-eloshaiker/openmediavault-nvidiamanagement/issues)

An [openmediavault](https://www.openmediavault.org/) 8 plugin that shows what your NVIDIA graphics card is doing: how busy it is, how much memory it uses, how hot it runs, which programs and containers are using it, and whether the driver will still work after the next kernel update. It mails you when the card gets too hot, reports an error, or loses its driver.

It works with any NVIDIA card the driver supports, in any box, not only QNAP models.

> **Status:** first release (8.0.0), in OMV-Extras. Tested on one NAS so far.

## What you get

**System › NVIDIA GPU**, with seven pages:

- **Overview**: a bar for each reading, refreshed every few seconds: load (the peak and the average of the last few seconds, so short bursts such as a Plex transcode still show), memory, temperature (as a share of the card's own limit), power (as a share of its power limit), video encoder and decoder, and fan. The temperature bar changes colour when a warning would be mailed.
- **Details**: everything (with bars for the readings that have a level) about each card in plain words, refreshed every few seconds: load, memory, temperature and how far it is from the card's limit, power and its limits, clock speeds, PCIe link speed, video encoder and decoder use (NVENC and NVDEC), and why the card is not running at full speed (idle, power limit, too hot).
- **Programs**: every program using a GPU, how much GPU memory it uses (as a bar), and the Docker, Podman or Kubernetes container it runs in, with its compose project.
- **Health**: checks for the driver and kernel, each with what to do. Is the driver loaded? Does it match the installed version after an update? Is it built for the running kernel, and for every other installed kernel (so the GPU does not disappear after a reboot)? Is Secure Boot in the way? Is a conflicting driver loaded?
- **GPU errors**: errors the driver reported since the last start (Xid errors), with what each one means.
- **Driver**: your card's name and hardware ID, the installed driver, and buttons to install NVIDIA's driver from NVIDIA's own package source (GTX 16, RTX 20 and newer cards) and to remove it again. A window shows the progress. The install builds the driver for every installed kernel, and undoes its changes if NVIDIA's own tool says your card is not supported. A button that cannot work is greyed out, and the table says why.
- **Notifications**: what to mail you about.

![System › NVIDIA GPU › Overview: load, memory, temperature, power, video encoder and decoder, and fan as bars](images/overview.jpg)

![System › NVIDIA GPU › Driver: the driver check, with Install driver greyed out because this plugin already installed the driver](images/driver.jpg)

<details>
<summary>More screenshots: the menu, Programs and Health</summary>

![System › NVIDIA GPU: one tile per page](images/nvidia-gpu-menu.jpg)

![System › NVIDIA GPU › Programs: each program using the GPU, its container, compose project and GPU memory](images/programs.jpg)

![System › NVIDIA GPU › Health: driver and kernel checks, all good](images/health.jpg)

</details>

**Dashboard widgets**: the same bars as the Overview page, the programs using the GPU, and gauges for load, memory and temperature.

**Notifications** by email (System › Notification), for:

- a card getting close to its temperature limit;
- GPU errors and a card that stops answering;
- a driver that is missing for the running kernel or an installed kernel, or does not match after an update.

## Requirements

- openmediavault 8.
- An NVIDIA card. For GTX 16, RTX 20 and newer cards, **System › NVIDIA GPU › Driver › Install driver** installs NVIDIA's driver (needs internet access and a restart afterwards). Older cards need a driver installed by hand. A driver you installed yourself also works; the plugin then leaves it alone. Without a card or driver the plugin does no harm: the pages say what is missing.

## Install

The plugin is in [OMV-Extras](https://wiki.omv-extras.org/).

1. If OMV-Extras isn't installed yet, install it first, as its wiki describes.
2. In the OMV web interface, open **System › Plugins**, search for *nvidia*, select **openmediavault-nvidiamanagement** and click **Install**.
3. Reload the OMV web interface in your browser, then open **System › NVIDIA GPU**.
4. If no driver is installed, open the **Driver** page and click **Install driver**. Restart the NAS when it says so.
5. To get mail, turn on email in **System › Notification › Settings** and tick **NVIDIA GPU** in **System › Notification › Events**.

Updates come through **System › Update Management** like any other package.

Without OMV-Extras, you can install the `.deb` from the [latest release](https://github.com/nader-eloshaiker/openmediavault-nvidiamanagement/releases/latest) instead: copy it to the NAS and, as root, run `apt install ./openmediavault-nvidiamanagement_<version>_all.deb` in the same folder. To check the download first, also get `SHA256SUMS` from the release and run `sha256sum -c --ignore-missing SHA256SUMS` in the same folder. With the GitHub CLI, `gh attestation verify openmediavault-nvidiamanagement_<version>_all.deb --repo nader-eloshaiker/openmediavault-nvidiamanagement` also checks that the file was built by this repository's release workflow.

## What it cannot do

Being honest about the limits of the NVIDIA driver on a NAS without a screen:

- **No per-container GPU memory limits** on GeForce and most workstation cards. NVIDIA only offers that on data-centre cards (MIG) or with a paid vGPU licence. The Programs page shows who uses how much; it cannot cap it.
- **No fan control and no overclocking.** NVIDIA's tools for these need a desktop (an X server), which a NAS does not run.
- **Readings every few seconds** (5 to 60, your choice). For load, encoder and decoder the bars show the peak and the average of the last 15 seconds or so (what the driver keeps). Memory, temperature and power are single readings.
- **No history graphs** yet.

Later phases (not built yet) may add the settings the driver allows without a desktop (power limit, persistence mode, compute mode) and help with giving containers a GPU. See the [design](https://github.com/nader-eloshaiker/openmediavault-nvidiamanagement/blob/main/docs/design.md).

## Security

- Every page and widget is for administrators only.
- The monitor runs as an unprivileged user with no network access and never changes any GPU setting. It reads the card with `nvidia-smi` and the kernel log through the journal.
- Program and container names are shown as plain text only.
- **Install driver** adds NVIDIA's package source through NVIDIA's `cuda-keyring` package, which the plugin checks against a fixed SHA-256 before installing it. After that, apt trusts NVIDIA's signing key for NVIDIA's repository, as with an install by hand following NVIDIA's guide. There is no apt pinning, so OMV's updates also take newer versions of packages that NVIDIA's repository shares with Debian (today: `dkms`). **Remove driver** takes the source away again.

## Licence

GPL-3.0-or-later. See [LICENSE](https://github.com/nader-eloshaiker/openmediavault-nvidiamanagement/blob/main/LICENSE).
