"""Unit tests for nvidiamgmt-driver. No GPU, no root, no network: a fake
root directory and a fake apt/dpkg that track installed packages.

Run with: python3 -m unittest discover -s tests -v
"""

import fcntl
import hashlib
import importlib.machinery
import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
import unittest.mock
from contextlib import redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
SBIN = os.path.join(HERE, os.pardir, "usr", "sbin")

sys.dont_write_bytecode = True


def _load(name, path):
    loader = importlib.machinery.SourceFileLoader(name, path)
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


nv = _load("nvidiamgmtd", os.path.join(SBIN, "nvidiamgmtd"))
drv = _load("nvidiamgmt_driver", os.path.join(SBIN, "nvidiamgmt-driver"))

KERNEL = "6.12.48+deb13-amd64"
# nvidia-driver-assistant 0.68.70.10-1's output on Debian 13 with an RTX
# 2000E Ada (exit code 0), as seen on the reference test NAS.
OPEN = ("Detected GPUs:\n  NVIDIA RTX 2000E Ada Generation - (pci_id 0x28B0)"
        "\n\nDetected system:\n  Debian GNU/Linux 13\n\n"
        "Please copy and paste the following command to install the open "
        "kernel module flavour:\n  sudo apt-get install -Vy nvidia-open\n")
LEGACY = OPEN.replace("open kernel", "legacy kernel").replace(
    "nvidia-open", "cuda-drivers")
KEYRING_BYTES = b"fake cuda-keyring"
BASE = {"bash", "python3", "pciutils"}
DRIVER_DEPS = ["dkms", "gcc", "make", "libnvidia-encode1", "libnvcuvid1",
               "firmware-nvidia-gsp", "nvidia-persistenced"]


def verb(argv):
    """The apt-get command word, skipping -y and -o pairs."""
    rest = argv[1:]
    while rest and rest[0].startswith("-"):
        rest = rest[2:] if rest[0] == "-o" else rest[1:]
    return rest[0], rest[1:]


class FakeNas:
    """A fake root tree plus a runner that acts like apt and dpkg."""

    def __init__(self, root, installed=BASE):
        self.root = root
        self.installed = set(installed)
        self.available = set()
        self.calls = []
        self.fail = set()
        self.assistant = (0, OPEN)
        self.purge_extra = []
        # Packages whose removal script refuses (as sudo's does when root
        # has no password): a purge that includes one removes nothing.
        self.stubborn = set()
        self.keyring = KEYRING_BYTES
        # What apt's downloader leaves behind: "file", or what a hostile
        # _apt user could put there instead ("symlink", "fifo").
        self.download_as = "file"
        self.downloaded = None      # the path apt-helper wrote to
        self.installed_deb = None   # (path, bytes) dpkg -i was given
        self.build_for = [KERNEL]

    # -- fake tree ---------------------------------------------------------

    def write(self, relative, text):
        path = os.path.join(self.root, relative)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(text)

    def add_card(self, slot="0000:01:00.0", device="0x1f82",
                 klass="0x030000", vendor="0x10de"):
        base = "sys/bus/pci/devices/%s/" % slot
        self.write(base + "vendor", vendor + "\n")
        self.write(base + "class", klass + "\n")
        self.write(base + "device", device + "\n")

    def add_kernel(self, kernel, headers=True):
        self.write("boot/vmlinuz-" + kernel, "")
        self.write("lib/modules/%s/modules.dep" % kernel,
                   "kernel/fs/ext4/ext4.ko.xz:\n")
        if headers:
            os.makedirs(os.path.join(self.root, "lib/modules", kernel,
                                     "build"), exist_ok=True)

    # -- runner ------------------------------------------------------------

    def capture(self, argv, timeout=120):
        self.calls.append(("capture", list(argv)))
        cmd = argv[0]
        if cmd == "dpkg-query" and argv[1] == "-W":
            return 0, "".join("%s\tii \n" % p for p in sorted(self.installed))
        if cmd == "dpkg-query" and argv[1] == "-S":
            return 1, ""
        if cmd == "lspci":
            return 0, ("Slot:\t%s\nClass:\tVGA compatible controller\n"
                       "Vendor:\tNVIDIA Corporation\n"
                       "Device:\tTU117 [GeForce GTX 1650]\n" % argv[-1])
        if cmd == "apt-cache":
            return 0, "".join(
                "%s:\n  Installed: (none)\n  Candidate: %s\n" %
                (p, "1.0" if p in self.available else "(none)")
                for p in argv[2:])
        if cmd == "dpkg" and argv[1] == "--print-architecture":
            return 0, "amd64\n"
        if cmd == drv.ASSISTANT:
            return self.assistant
        if argv[:3] == ["apt-get", "-s", "purge"]:
            return 0, "".join("Purg %s [1.0]\n" % p
                              for p in argv[3:] + self.purge_extra)
        raise AssertionError("unexpected capture %r" % argv)

    def stream(self, argv, timeout=3600):
        self.calls.append(("stream", list(argv)))
        cmd = argv[0]
        if cmd.endswith("apt-helper"):
            if "download" in self.fail:
                return 100
            self.downloaded = argv[3]
            if self.download_as == "symlink":
                good = os.path.join(self.root, "good.deb")
                with open(good, "wb") as f:
                    f.write(self.keyring)
                os.symlink(good, argv[3])
            elif self.download_as == "fifo":
                os.mkfifo(argv[3])
            else:
                with open(argv[3], "wb") as f:
                    f.write(self.keyring)
            return 0
        if cmd == "dpkg" and argv[1] == "-i":
            # A hostile _apt user swaps the download after root checked it.
            if self.downloaded and os.path.exists(self.downloaded):
                with open(self.downloaded, "wb") as f:
                    f.write(b"evil package")
            with open(argv[2], "rb") as f:
                self.installed_deb = (argv[2], f.read())
            self.installed.add("cuda-keyring")
            self.write("etc/apt/sources.list.d/cuda-debian13-x86_64.list",
                       "deb [signed-by=x] https://developer.download.nvidia"
                       ".com/compute/cuda/repos/debian13/x86_64/ /\n")
            return 0
        if cmd in ("update-initramfs", "systemctl"):
            return 0
        if cmd == "apt-get":
            word, packages = verb(argv)
            if word in self.fail:
                return 100
            if word == "update":
                return 0
            if word == "install":
                if drv.ASSISTANT in packages:
                    self.installed.update([drv.ASSISTANT, "python3-apt"])
                if "nvidia-driver-cuda" in packages:
                    if "driver" in self.fail:
                        return 100
                    self.installed.update(packages + DRIVER_DEPS)
                    if "build" in self.fail:
                        # dpkg unpacked everything, then DKMS failed.
                        return 100
                    for kernel in self.build_for:
                        self.write("lib/modules/%s/modules.dep" % kernel,
                                   "updates/dkms/nvidia.ko.xz:\n")
                else:
                    self.installed.update(packages)
                return 0
            if word == "purge":
                if self.stubborn & set(packages):
                    return 100
                self.installed.difference_update(packages)
                if "cuda-keyring" in packages:
                    os.unlink(os.path.join(
                        self.root,
                        "etc/apt/sources.list.d/cuda-debian13-x86_64.list"))
                return 0
        raise AssertionError("unexpected stream %r" % argv)

    def streamed(self, first):
        return [c[1] for c in self.calls
                if c[0] == "stream" and c[1][0] == first]


class Base(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.nas = FakeNas(self.root)
        self.nas.write("etc/os-release",
                       'ID=debian\nVERSION_CODENAME=trixie\n')
        self.nas.add_card()
        self.nas.add_kernel(KERNEL)
        self.system = drv.System(self.root, self.nas, KERNEL, nv)
        self.system.free_bytes = lambda: 50 * 2 ** 30
        self.sha = drv.KEYRING_SHA256
        drv.KEYRING_SHA256 = hashlib.sha256(KEYRING_BYTES).hexdigest()
        self.addCleanup(setattr, drv, "KEYRING_SHA256", self.sha)

    def plan(self):
        return drv.plan(self.system)

    def ids(self, items):
        return [i["id"] for i in items]

    def quiet(self, function, *args):
        out = io.StringIO()
        with redirect_stdout(out):
            rc = function(*args)
        return rc, out.getvalue()


class Environment(unittest.TestCase):
    def test_commands_get_a_clean_environment(self):
        env = drv.command_env({"PATH": "/usr/local/sbin:/usr/bin",
                               "PYTHONPATH": "/tmp/evil", "LD_PRELOAD": "x",
                               "https_proxy": "http://proxy:3128"})
        self.assertEqual(env["PATH"], drv.PATH)
        self.assertNotIn("/usr/local", env["PATH"])
        self.assertNotIn("PYTHONPATH", env)
        self.assertNotIn("LD_PRELOAD", env)
        self.assertEqual(env["https_proxy"], "http://proxy:3128")
        self.assertEqual(env["DEBIAN_FRONTEND"], "noninteractive")

    def test_runner_uses_it(self):
        with unittest.mock.patch.dict(os.environ, {"EVIL": "1"}):
            rc, out = drv.Runner().capture(
                ["/bin/sh", "-c", 'echo "$PATH|${EVIL:-none}"'])
        self.assertEqual((rc, out.strip()), (0, drv.PATH + "|none"))


class Plan(Base):
    def test_clean_system(self):
        p = self.plan()
        self.assertEqual(p["state"], "none")
        self.assertEqual(p["blockers"], [])
        self.assertEqual(p["cards"], [{"slot": "0000:01:00.0",
                                       "id": "10de:1f82",
                                       "name": "NVIDIA TU117 [GeForce GTX 1650]"}])
        self.assertEqual(p["link"], drv.LINK)
        self.assertEqual(p["kernels"][0]["headers"], "installed")
        self.assertFalse(p["kernels"][0]["module"])
        self.assertFalse(p["loaded"])
        json.dumps(p)

    def test_removed_driver_still_loaded(self):
        # After Remove driver and before the restart.
        self.nas.write("sys/module/nvidia/version", "620.70.10\n")
        p = self.plan()
        self.assertEqual(p["state"], "none")
        self.assertTrue(p["loaded"])

    def test_only_nvidia_display_devices(self):
        self.nas.add_card("0000:01:00.1", "0x10fa", klass="0x040300")
        self.nas.add_card("0000:02:00.0", "0x1234", vendor="0x8086")
        self.assertEqual(len(self.plan()["cards"]), 1)

    def test_no_card(self):
        shutil.rmtree(os.path.join(self.root, "sys"))
        self.assertIn("no_card", self.ids(self.plan()["blockers"]))

    def test_other_driver_package(self):
        self.nas.installed.add("nvidia-driver-cuda")
        p = self.plan()
        self.assertEqual(p["state"], "other")
        self.assertEqual(self.ids(p["blockers"]), ["other_driver"])

    def test_nvidia_source_without_packages(self):
        self.nas.write("etc/apt/sources.list.d/cuda.list",
                       "deb https://developer.download.nvidia.com/x /\n")
        self.assertEqual(self.plan()["state"], "other")

    def test_commented_source_is_ignored(self):
        self.nas.write("etc/apt/sources.list.d/cuda.list",
                       "# deb https://developer.download.nvidia.com/x /\n")
        self.assertEqual(self.plan()["state"], "none")

    def test_runfile_driver(self):
        self.nas.write("usr/bin/nvidia-uninstall", "")
        self.assertEqual(self.plan()["state"], "other")

    def test_blockers(self):
        self.nas.write("etc/os-release", "VERSION_CODENAME=bookworm\n")
        self.nas.write(nv.SECURE_BOOT_VAR, "\x06\x00\x00\x00\x01")
        self.nas.write("var/lib/openmediavault/dirtymodules.json",
                       '["nvidiamanagement"]')
        self.system.free_bytes = lambda: 2 ** 30
        self.assertEqual(sorted(self.ids(self.plan()["blockers"])),
                         ["debian_release", "secure_boot", "space",
                          "unapplied_changes"])

    def test_headers(self):
        pve = "7.0.14-31-pve"
        old = "6.12.30+deb13-amd64"
        self.nas.add_kernel(pve, headers=False)
        self.nas.add_kernel(old, headers=False)
        self.nas.available = {"proxmox-headers-" + pve}
        self.system.kernel = pve
        p = self.plan()
        kernels = {k["kernel"]: k for k in p["kernels"]}
        self.assertEqual(kernels[pve]["headers"], "available")
        self.assertTrue(kernels[pve]["running"])
        self.assertEqual(kernels[old]["headers"], "missing")
        self.assertEqual(p["blockers"], [])
        self.assertEqual(self.ids(p["warnings"]), ["headers_other"])
        self.nas.available = set()
        self.assertEqual(self.ids(self.plan()["blockers"]),
                         ["headers_running"])

    def test_headers_names(self):
        self.assertEqual(drv.headers_package("7.0.14-31-pve"),
                         "proxmox-headers-7.0.14-31-pve")
        self.assertEqual(drv.headers_meta("7.0.14-31-pve"),
                         "proxmox-default-headers")
        self.assertEqual(drv.headers_package(KERNEL), "linux-headers-" + KERNEL)
        self.assertEqual(drv.headers_meta(KERNEL), "linux-headers-amd64")


class Parsing(unittest.TestCase):
    def test_verdict(self):
        self.assertEqual(drv.verdict(0, OPEN), "open")
        self.assertEqual(drv.verdict(0, LEGACY), "legacy")
        self.assertIsNone(drv.verdict(1, OPEN))
        self.assertIsNone(drv.verdict(0, "Error: Failed to find a suitable "
                                         "driver"))

    def test_removal_guard(self):
        out = ("Purg nvidia-driver-cuda [620]\nPurg cuda-keyring [1.1-1]\n"
               "Remv jellyfin-ffmpeg [7]\nInst x\n")
        self.assertEqual(drv.removal_guard(out, {"nvidia-driver-cuda",
                                                 "cuda-keyring"}),
                         ["jellyfin-ffmpeg"])

    def test_clean(self):
        self.assertEqual(drv.clean("a\x1b[1mb\nc"), "a [1mb\nc")
        self.assertEqual(len(drv.clean("x" * 9000)), 4000)


class Install(Base):
    def install(self):
        return self.quiet(drv.Installer(self.system).run)

    def test_install(self):
        rc, out = self.install()
        self.assertEqual(rc, 0, out)
        record = self.system.record()
        self.assertTrue(record["complete"])
        self.assertIn("nvidia-driver-cuda", record["packages"])
        self.assertIn("cuda-keyring", record["packages"])
        self.assertIn(drv.ASSISTANT, record["packages"])
        self.assertNotIn("bash", record["packages"])
        self.assertEqual(record["files"], ["/" + drv.BLACKLIST])
        with open(os.path.join(self.root, drv.BLACKLIST)) as f:
            self.assertIn("blacklist nvidiafb", f.read())
        self.assertEqual(self.plan()["state"], "ours")
        self.assertIn("installed", self.ids(self.plan()["blockers"]))
        self.assertIn("Restart the NAS", out)
        # NVIDIA's package leaves its persistence service off.
        self.assertEqual(self.nas.streamed("systemctl"),
                         [["systemctl", "enable", drv.PERSISTENCED]])
        # The download went to a private directory that is gone afterwards.
        self.assertEqual(os.listdir(os.path.join(self.root, drv.CACHE_DIR)),
                         [])
        mode = os.stat(os.path.join(self.root, drv.STATE_DIR)).st_mode
        self.assertEqual(mode & 0o777, 0o700)

    def test_reinstall_while_loaded_starts_persistenced(self):
        # Remove driver, then Install driver again without a restart.
        self.nas.write("sys/module/nvidia/version", "620.70.10\n")
        rc, out = self.install()
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.nas.streamed("systemctl"),
                         [["systemctl", "enable", drv.PERSISTENCED],
                          ["systemctl", "start", drv.PERSISTENCED]])

    def test_existing_nvidiafb_blacklist(self):
        self.nas.write("etc/modprobe.d/local.conf", "blacklist nvidiafb\n")
        rc, out = self.install()
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.system.record()["files"], [])

    def test_headers_installed_for_other_kernels(self):
        pve = "7.0.14-31-pve"
        self.nas.add_kernel(pve, headers=False)
        self.nas.available = {"proxmox-headers-" + pve,
                              "linux-headers-amd64"}
        rc, out = self.install()
        self.assertEqual(rc, 0, out)
        installs = [verb(c)[1] for c in self.nas.streamed("apt-get")
                    if verb(c)[0] == "install"]
        self.assertIn("proxmox-headers-" + pve, installs[-1])
        self.assertIn("linux-headers-amd64", installs[-1])
        self.assertIn("no driver for kernel " + pve, out)

    def test_blocked(self):
        self.nas.installed.add("nvidia-open")
        rc, out = self.install()
        self.assertEqual(rc, 2)
        self.assertIn("other_driver", out)
        self.assertEqual(self.nas.streamed("apt-get"), [])
        self.assertIsNone(self.system.record())

    def test_nvidia_says_legacy(self):
        self.nas.assistant = (0, LEGACY)
        rc, out = self.install()
        self.assertEqual(rc, 3, out)
        self.assertIn("does not recommend the open driver", out)
        self.assertIn("legacy kernel module flavour", out)
        self.assertEqual(self.nas.installed, BASE)
        self.assertIsNone(self.system.record())
        self.assertEqual(self.plan()["state"], "none")
        self.assertFalse(any(verb(c)[0] == "install" and
                             "nvidia-driver-cuda" in c
                             for c in self.nas.streamed("apt-get")))

    def test_assistant_error(self):
        self.nas.assistant = (1, "Error: Failed to find a suitable driver\n")
        rc, _ = self.install()
        self.assertEqual(rc, 3)
        self.assertEqual(self.nas.installed, BASE)

    def test_checksum_mismatch(self):
        self.nas.keyring = b"something else"
        rc, out = self.install()
        self.assertEqual(rc, 1)
        self.assertIn("did not match", out)
        self.assertNotIn(["dpkg", "-i"], [c[:2] for c in
                                          self.nas.streamed("dpkg")])
        self.assertIsNone(self.system.record())

    def test_dpkg_gets_roots_checked_copy(self):
        rc, out = self.install()
        self.assertEqual(rc, 0, out)
        path, data = self.nas.installed_deb
        # Not the file _apt wrote, and not in _apt's directory: a swap
        # there after the check changes nothing.
        self.assertEqual(data, KEYRING_BYTES)
        self.assertNotEqual(os.path.dirname(path),
                            os.path.dirname(self.nas.downloaded))
        self.assertFalse(os.path.exists(os.path.dirname(self.nas.downloaded)))

    def test_linked_download_is_refused(self):
        # Even a link to the right bytes: root does not follow it.
        self.nas.download_as = "symlink"
        rc, out = self.install()
        self.assertEqual(rc, 1)
        self.assertIn("did not match", out)
        self.assertIsNone(self.nas.installed_deb)
        self.assertEqual(self.nas.installed, BASE)

    def test_fifo_download_does_not_hang(self):
        self.nas.download_as = "fifo"
        rc, out = self.install()
        self.assertEqual(rc, 1)
        self.assertIn("did not match", out)
        self.assertIsNone(self.nas.installed_deb)

    def test_read_download_limits(self):
        path = os.path.join(self.root, "big")
        with open(path, "wb") as f:
            f.write(b"x" * 11)
        self.assertEqual(drv.read_download(path, 11), b"x" * 11)
        self.assertIsNone(drv.read_download(path, 10))
        self.assertIsNone(drv.read_download(self.root))
        self.assertIsNone(drv.read_download(path + ".missing"))

    def test_download_fails(self):
        self.nas.fail.add("download")
        rc, out = self.install()
        self.assertEqual(rc, 1)
        self.assertIn("Could not download", out)
        self.assertEqual(self.nas.installed, BASE)

    def test_driver_install_fails(self):
        self.nas.fail.add("driver")
        rc, out = self.install()
        self.assertEqual(rc, 1)
        self.assertIn("did not install", out)
        self.assertEqual(self.nas.installed, BASE)
        self.assertIsNone(self.system.record())

    def test_build_deps_and_no_recommends(self):
        rc, out = self.install()
        self.assertEqual(rc, 0, out)
        argv = [c for c in self.nas.streamed("apt-get")
                if "nvidia-driver-cuda" in c][0]
        self.assertIn("libdw1t64", argv)
        self.assertIn("APT::Install-Recommends=false", argv)
        self.assertIn("libdw1t64", self.system.record()["packages"])

    def test_build_deps_already_there(self):
        self.nas.installed.add("libdw1t64")
        rc, out = self.install()
        self.assertEqual(rc, 0, out)
        argv = [c for c in self.nas.streamed("apt-get")
                if "nvidia-driver-cuda" in c][0]
        self.assertNotIn("libdw1t64", argv)
        # Not ours, so neither a failed install nor Remove takes it away.
        self.assertNotIn("libdw1t64", self.system.record()["packages"])

    def test_failed_build_is_undone(self):
        # Seen on real hardware: the packages unpack, then DKMS fails.
        self.nas.fail.add("build")
        rc, out = self.install()
        self.assertEqual(rc, 1, out)
        self.assertEqual(self.nas.installed, BASE)
        self.assertIsNone(self.system.record())
        self.assertIn("as it was before", out)

    def test_undo_goes_on_past_a_stubborn_package(self):
        self.nas.fail.add("build")
        self.nas.stubborn.add("gcc")
        rc, out = self.install()
        self.assertEqual(rc, 1, out)
        # NVIDIA's packages first, then the others one by one.
        self.assertEqual(self.nas.installed, BASE | {"gcc"})
        self.assertIn("could not be removed: gcc", out)
        self.assertIn("do no harm", out)
        self.assertIsNone(self.system.record())

    def test_undo_stops_if_nvidia_packages_stay(self):
        self.nas.fail.add("build")
        self.nas.stubborn.add("nvidia-persistenced")
        rc, out = self.install()
        self.assertEqual(rc, 1, out)
        self.assertIn("nvidia-persistenced", self.nas.installed)
        self.assertIn("NVIDIA packages could not be removed", out)
        # The record stays, so the Driver tab offers Remove driver.
        self.assertIsNotNone(self.system.record())

    def test_not_built_for_running_kernel(self):
        self.nas.build_for = []
        rc, out = self.install()
        self.assertEqual(rc, 1)
        self.assertIn("not built for the running kernel", out)
        self.assertEqual(self.nas.installed, BASE)
        self.assertFalse(os.path.exists(os.path.join(self.root,
                                                     drv.BLACKLIST)))

    def test_unexpected_file_error_is_undone(self):
        self.nas.write("etc/modprobe.d", "a file where a directory belongs")
        rc, out = self.install()
        self.assertEqual(rc, 1)
        self.assertIn("Undoing", out)
        self.assertEqual(self.nas.installed, BASE)
        self.assertIsNone(self.system.record())

    def test_lock(self):
        path = os.path.join(self.root, drv.LOCK)
        os.makedirs(os.path.dirname(path))
        with open(path, "w") as held:
            fcntl.flock(held, fcntl.LOCK_EX)
            rc, out = self.quiet(drv.locked, lambda s: 0, self.system)
        self.assertEqual(rc, 4)
        self.assertIn("Another", out)

    def test_lock_is_private(self):
        rc, out = self.quiet(drv.locked, lambda s: 0, self.system)
        self.assertEqual(rc, 0, out)
        path = os.path.join(self.root, drv.LOCK)
        self.assertFalse(drv.LOCK.startswith("run/lock/"))
        self.assertEqual(os.stat(os.path.dirname(path)).st_mode & 0o777,
                         0o700)
        self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)

    def test_linked_lock_is_not_followed(self):
        path = os.path.join(self.root, drv.LOCK)
        os.makedirs(os.path.dirname(path))
        target = os.path.join(self.root, "etc-file")
        with open(target, "w") as f:
            f.write("keep")
        os.symlink(target, path)
        rc, out = self.quiet(drv.locked, lambda s: 0, self.system)
        self.assertEqual(rc, 1)
        self.assertIn("Could not take the driver lock", out)
        with open(target) as f:
            self.assertEqual(f.read(), "keep")


class Remove(Base):
    def setUp(self):
        super().setUp()
        rc, out = self.quiet(drv.Installer(self.system).run)
        self.assertEqual(rc, 0, out)

    def test_remove_keeps_general_tools(self):
        rc, out = self.quiet(drv.remove, self.system)
        self.assertEqual(rc, 0, out)
        for kept in ("dkms", "gcc", "make", "python3-apt"):
            self.assertIn(kept, self.nas.installed)
        for gone in ("nvidia-driver-cuda", "nvidia-kernel-open-dkms",
                     "cuda-keyring", drv.ASSISTANT, "libnvidia-encode1",
                     "libnvcuvid1", "firmware-nvidia-gsp"):
            self.assertNotIn(gone, self.nas.installed)
        self.assertFalse(os.path.exists(os.path.join(self.root,
                                                     drv.BLACKLIST)))
        self.assertIsNone(self.system.record())
        self.assertEqual(self.plan()["state"], "none")
        self.assertIn(["systemctl", "disable", drv.PERSISTENCED],
                      self.nas.streamed("systemctl"))

    def test_remove_stops_if_other_software_would_go(self):
        self.nas.purge_extra = ["jellyfin-ffmpeg"]
        rc, out = self.quiet(drv.remove, self.system)
        self.assertEqual(rc, 1)
        self.assertIn("jellyfin-ffmpeg", out)
        self.assertIn("nvidia-driver-cuda", self.nas.installed)
        self.assertIsNotNone(self.system.record())

    def test_remove_without_record(self):
        self.system.drop_record()
        rc, out = self.quiet(drv.remove, self.system)
        self.assertEqual(rc, 2)
        self.assertIn("did not install", out)


class Main(unittest.TestCase):
    def test_usage(self):
        err = io.StringIO()
        with unittest.mock.patch("sys.stderr", err):
            self.assertEqual(drv.main(["bogus"]), 64)


if __name__ == "__main__":
    unittest.main()
