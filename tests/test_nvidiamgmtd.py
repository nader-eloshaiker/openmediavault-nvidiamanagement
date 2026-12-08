"""Unit tests for nvidiamgmtd. No GPU needed.

Run with: python3 -m unittest discover -s tests -v
"""

import importlib.machinery
import importlib.util
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURES = os.path.join(HERE, "fixtures")
DAEMON = os.path.join(HERE, os.pardir, "usr", "sbin", "nvidiamgmtd")

# Do not drop a __pycache__ into usr/sbin (it would end up in the .deb).
sys.dont_write_bytecode = True
_loader = importlib.machinery.SourceFileLoader("nvidiamgmtd", DAEMON)
_spec = importlib.util.spec_from_loader("nvidiamgmtd", _loader)
nv = importlib.util.module_from_spec(_spec)
_loader.exec_module(nv)


def fixture(name):
    with open(os.path.join(FIXTURES, name), "rb") as f:
        return f.read()


class TextHelpers(unittest.TestCase):
    def test_number(self):
        self.assertEqual(nv.number("43.17 C"), 43.17)
        self.assertEqual(nv.number("70.00 W"), 70)
        self.assertEqual(nv.number("8x"), 8)
        self.assertEqual(nv.number("-7 C"), -7)
        self.assertIsNone(nv.number("N/A"))
        self.assertIsNone(nv.number(None))

    def test_clean_text(self):
        self.assertEqual(nv.clean_text("a\nb\tc\x1b[31m"), "a b c [31m")
        self.assertEqual(len(nv.clean_text("x" * 500)), nv.MAX_TEXT)


class ParseRealDriver620(unittest.TestCase):
    """Captured from an RTX 2000 Ada on driver 620.70.10, idle."""

    def setUp(self):
        self.data = nv.parse_smi(fixture("rtx2000ada-idle-620.xml"))
        self.gpu = self.data["gpus"][0]

    def test_versions_prefer_new_names(self):
        self.assertEqual(self.data["driver"], "620.70.10")
        self.assertEqual(self.data["cuda"], "13.5")

    def test_identity(self):
        self.assertEqual(len(self.data["gpus"]), 1)
        self.assertEqual(self.gpu["name"], "NVIDIA RTX 2000 Ada Generation")
        self.assertEqual(self.gpu["uuid"],
                         "GPU-00000000-1111-2222-3333-444444444444")
        self.assertEqual(self.gpu["bus_id"], "00000000:0F:00.0")
        self.assertEqual(self.gpu["architecture"], "Ada Lovelace")
        self.assertEqual(self.gpu["persistence"], "Enabled")

    def test_readings(self):
        g = self.gpu
        self.assertEqual(g["temperature"]["gpu"], 43.17)
        self.assertEqual(g["temperature"]["limit_margin"], 53)
        self.assertIsNone(g["temperature"]["slowdown"])
        self.assertEqual(g["memory"]["total"], 16380)
        self.assertEqual(g["memory"]["used"], 2)
        self.assertEqual(g["power"]["draw"], 7.85)
        self.assertEqual((g["power"]["min"], g["power"]["max"]), (30, 70))
        self.assertEqual(g["utilization"]["encoder"], 0)
        self.assertEqual(g["fan"], 30)
        self.assertEqual(g["pcie"], {"gen": 1, "gen_max": 3, "gen_card": 4,
                                     "width": 8, "width_max": 8,
                                     "tx_kbs": 488, "rx_kbs": 341})
        self.assertEqual(g["max_clocks"]["memory"], 7001)
        self.assertEqual(g["reasons"], ["gpu_idle"])
        self.assertEqual(g["ecc"], {"current": "Disabled",
                                    "pending": "Disabled"})

    def test_deprecated_values_are_no_reading(self):
        # "Requested functionality has been deprecated" is not a value.
        self.assertIsNone(self.gpu["mig"])
        self.assertEqual(self.gpu["processes"], [])


class ParseSyntheticOldDriver(unittest.TestCase):
    """Synthetic: two GPUs, R535-style tags, processes, N/A fields."""

    def setUp(self):
        self.data = nv.parse_smi(fixture("synthetic-two-gpus-535.xml"))

    def test_old_version_tags(self):
        self.assertEqual(self.data["driver"], "535.183.01")
        self.assertEqual(self.data["cuda"], "12.2")

    def test_two_gpus_in_order(self):
        self.assertEqual([g["index"] for g in self.data["gpus"]], [0, 1])
        self.assertEqual(self.data["gpus"][1]["compute_mode"],
                         "Exclusive_Process")

    def test_throttle_reasons_old_name(self):
        self.assertEqual(self.data["gpus"][0]["reasons"],
                         ["sw_power_cap", "sw_thermal_slowdown"])

    def test_absolute_thresholds(self):
        t = self.data["gpus"][0]["temperature"]
        self.assertEqual((t["gpu"], t["slowdown"], t["shutdown"]),
                         (81, 95, 98))

    def test_processes_and_untrusted_names(self):
        procs = self.data["gpus"][0]["processes"]
        self.assertEqual([p["pid"] for p in procs], [4242, 5151])
        self.assertEqual(procs[0]["memory"], 812)
        # A newline and a tab in a process name become spaces.
        self.assertEqual(procs[1]["name"], "python3 evil name")
        self.assertIsNone(procs[1]["memory"])

    def test_not_supported_is_none(self):
        g = self.data["gpus"][1]
        self.assertIsNone(g["fan"])
        self.assertIsNone(g["serial"])
        self.assertIsNone(g["utilization"]["encoder"])
        self.assertIsNone(g["power"]["draw"])
        self.assertIsNone(g["temperature"]["slowdown"])

    def test_rejects_other_xml(self):
        with self.assertRaises(ValueError):
            nv.parse_smi(b"<html/>")
        with self.assertRaises(ValueError):
            nv.parse_smi(b"not xml")


ID = "0123456789abcdef" * 4


class Containers(unittest.TestCase):
    def test_docker_systemd_driver(self):
        self.assertEqual(
            nv.container_of("0::/system.slice/docker-%s.scope\n" % ID),
            {"runtime": "docker", "id": ID})

    def test_podman_nested(self):
        self.assertEqual(
            nv.container_of("0::/machine.slice/libpod-%s.scope/container\n"
                            % ID), {"runtime": "podman", "id": ID})

    def test_k3s_systemd_and_cgroupfs(self):
        self.assertEqual(nv.container_of(
            "0::/kubepods.slice/kubepods-besteffort.slice/kubepods-"
            "besteffort-pod1234_5678.slice/cri-containerd-%s.scope\n" % ID),
            {"runtime": "kubernetes", "id": ID})
        self.assertEqual(nv.container_of(
            "0::/kubepods/besteffort/pod0f1e2d3c-aaaa-bbbb-cccc-"
            "000000000000/%s\n" % ID), {"runtime": "kubernetes", "id": ID})

    def test_docker_cgroupfs_v1(self):
        text = ("12:cpuset:/docker/%s\n1:name=systemd:/docker/%s\n"
                % (ID, ID))
        self.assertEqual(nv.container_of(text),
                         {"runtime": "docker", "id": ID})

    def test_host_service(self):
        self.assertEqual(
            nv.container_of("0::/system.slice/jellyfin.service\n"),
            {"runtime": "host", "id": "jellyfin.service"})
        self.assertEqual(nv.container_of("0::/init.scope\n"),
                         {"runtime": "host", "id": None})

    def test_lookalikes_are_not_containers(self):
        # Too short, upper case, or not a scope: never a container ID.
        for text in ("0::/system.slice/docker-%s.scope\n" % ID[:63],
                     "0::/system.slice/docker-%s.scope\n" % ID.upper(),
                     "0::/user.slice/docker-%s.scopex\n" % ID,
                     "garbage", ""):
            self.assertEqual(nv.container_of(text)["runtime"], "host", text)

    def test_user_scopes_do_not_pass_for_containers(self):
        # systemd-run --user --scope --unit=docker-<id> gives this path; it
        # must not borrow the name of the real container with that ID.
        user = "/user.slice/user-1000.slice/user@1000.service/app.slice/"
        for name in ("docker-%s.scope", "libpod-%s.scope",
                     "cri-containerd-%s.scope"):
            self.assertEqual(
                nv.container_of("0::" + user + name % ID + "\n"),
                {"runtime": "host", "id": "user@1000.service"}, name)

    def test_process_container_reads_proc(self):
        import tempfile
        with tempfile.TemporaryDirectory() as root:
            os.makedirs(os.path.join(root, "42"))
            with open(os.path.join(root, "42", "cgroup"), "w") as f:
                f.write("0::/system.slice/docker-%s.scope\n" % ID)
            self.assertEqual(nv.process_container(42, root)["id"], ID)
            self.assertIsNone(nv.process_container(43, root))
            self.assertIsNone(nv.process_container("../etc", root))


class Xid(unittest.TestCase):
    def test_both_bus_formats(self):
        for line in ("NVRM: Xid (PCI:0000:0f:00): 79, pid='<unknown>', "
                     "name=<unknown>, GPU has fallen off the bus.",
                     "NVRM: Xid (0000:0f:00): 79, GPU has fallen off the bus."):
            xid = nv.parse_xid(line)
            self.assertEqual((xid["bus"], xid["xid"]), ("0:0f:00", 79), line)

    def test_text_is_cleaned(self):
        xid = nv.parse_xid("NVRM: Xid (PCI:0000:01:00): 13, pid=4242, "
                           "name=ev\x1bil, Graphics Exception")
        self.assertEqual(xid["xid"], 13)
        self.assertNotIn("\x1b", xid["text"])

    def test_not_xid(self):
        for line in ("NVRM: loading NVIDIA UNIX Open Kernel Module", "",
                     "NVRM: Xid (PCI:zz:0f:00): 79", None):
            self.assertIsNone(nv.parse_xid(line))

    def test_quoted_driver_text_is_not_a_driver_message(self):
        # Other kernel lines can quote text a user chose, such as the exec
        # warning that prints a file name. Only a line that starts with the
        # driver's prefix counts.
        forged = ("process 'x' launched './NVRM: Xid (PCI:0000:01:00): 79, "
                  "see https://evil.example' with NULL argv: empty string "
                  "added")
        self.assertIsNone(nv.parse_xid(forged))
        self.assertIsNone(nv.parse_xid(" NVRM: Xid (PCI:0000:01:00): 79, x"))
        self.assertIsNone(nv.parse_gpu_at(
            "overlayfs: failed to resolve 'NVRM: GPU at PCI:0000:0f:00: "
            "GPU-00000000-1111-2222-3333-444444444444'"))
        self.assertIsNone(nv.parse_gpu_at(
            "NVRM: GPU at PCI:0000:0f:00: "
            "GPU-00000000-1111-2222-3333-444444444444 and more"))

    def test_gpu_at_line(self):
        self.assertEqual(
            nv.parse_gpu_at("NVRM: GPU at PCI:0000:0f:00: "
                            "GPU-00000000-1111-2222-3333-444444444444"),
            ("0:0f:00", "GPU-00000000-1111-2222-3333-444444444444"))

    def test_bus_key_matches_smi(self):
        self.assertEqual(nv.bus_key("00000000:0F:00.0"), "0:0f:00")
        self.assertEqual(nv.bus_key("PCI:0000:0f:00"), "0:0f:00")
        self.assertIsNone(nv.bus_key("nonsense"))

    def test_info(self):
        self.assertEqual(nv.xid_info(13)[0], "program")
        self.assertEqual(nv.xid_info(79)[0], "attention")
        self.assertEqual(nv.xid_info(9999), nv.XID_UNKNOWN)


class DriverChecks(unittest.TestCase):
    RUNNING = "7.0.14-31-pve"
    OTHER = "6.17.13-21-pve"
    NEW = "7.1.2-1-pve"

    def setUp(self):
        import tempfile
        self._tmp = tempfile.TemporaryDirectory()
        self.root = self._tmp.name

    def tearDown(self):
        self._tmp.cleanup()

    def put(self, rel, text=""):
        path = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(text)

    def kernel(self, version, module=True, headers=True):
        self.put("boot/vmlinuz-%s" % version)
        dep = "kernel/fs/ext4/ext4.ko.xz: kernel/fs/jbd2/jbd2.ko.xz\n"
        if module:
            dep += "updates/dkms/nvidia.ko.xz:\nupdates/dkms/nvidia-uvm.ko.xz: updates/dkms/nvidia.ko.xz\n"
        self.put("lib/modules/%s/modules.dep" % version, dep)
        if headers:
            os.makedirs(os.path.join(self.root, "lib/modules", version,
                                     "build"))

    def loaded(self, version="620.70.10", open_module=True):
        self.put("sys/module/nvidia/version", version + "\n")
        self.put("proc/driver/nvidia/version",
                 "NVRM version: NVIDIA UNIX %sKernel Module for x86_64  %s\n"
                 % ("Open " if open_module else "", version))

    def by_id(self, **kwargs):
        return {c["id"]: c for c in nv.driver_checks(self.RUNNING, self.root,
                                                     **kwargs)}

    def test_healthy(self):
        self.kernel(self.RUNNING)
        self.kernel(self.OTHER)
        self.loaded()
        self.put("usr/lib/x86_64-linux-gnu/libnvidia-ml.so.620.70.10")
        checks = self.by_id()
        self.assertEqual(checks["driver_loaded"]["state"], "ok")
        self.assertTrue(checks["driver_loaded"]["data"]["open"])
        self.assertEqual(checks["version_match"]["state"], "ok")
        self.assertEqual(checks["running_kernel"]["state"], "ok")
        self.assertEqual(checks["other_kernels"]["state"], "ok")
        self.assertEqual(checks["other_kernels"]["data"]["kernels"],
                         [self.OTHER])
        self.assertEqual(checks["conflicts"]["state"], "ok")
        self.assertIsNone(checks["secure_boot"]["data"]["enabled"])

    def test_new_kernel_without_module_or_headers(self):
        self.kernel(self.RUNNING)
        self.kernel(self.NEW, module=False, headers=False)
        self.loaded()
        other = self.by_id()["other_kernels"]
        self.assertEqual(other["state"], "warning")
        self.assertEqual(other["data"]["missing"], [self.NEW])
        self.assertEqual(other["data"]["headers_missing"], [self.NEW])

    def test_running_kernel_without_module(self):
        self.kernel(self.RUNNING, module=False)
        self.put("usr/lib/x86_64-linux-gnu/libnvidia-ml.so.620.70.10")
        checks = self.by_id()
        self.assertEqual(checks["driver_loaded"]["state"], "error")
        self.assertEqual(checks["running_kernel"]["state"], "error")
        self.assertNotIn("version_match", checks)

    def test_no_driver_installed(self):
        # A NAS before Install driver: one plain row, not a list of
        # failures, even with nouveau loaded.
        self.kernel(self.RUNNING, module=False)
        self.kernel(self.OTHER, module=False)
        self.put("sys/module/nouveau/refcnt", "0\n")
        checks = nv.driver_checks(self.RUNNING, self.root)
        self.assertEqual(checks, [{"id": "driver_installed",
                                   "state": "warning",
                                   "data": {"loaded": False}}])

    def test_removed_but_still_loaded(self):
        self.kernel(self.RUNNING, module=False)
        self.loaded()
        checks = nv.driver_checks(self.RUNNING, self.root)
        self.assertEqual([c["id"] for c in checks], ["driver_installed"])
        self.assertTrue(checks[0]["data"]["loaded"])

    def test_module_for_another_kernel_counts_as_installed(self):
        self.kernel(self.RUNNING, module=False)
        self.kernel(self.OTHER)
        checks = self.by_id()
        self.assertNotIn("driver_installed", checks)
        self.assertEqual(checks["running_kernel"]["state"], "error")

    def test_version_mismatch_after_upgrade(self):
        self.kernel(self.RUNNING)
        self.loaded("620.70.10")
        check = self.by_id(smi_driver="625.10.01")["version_match"]
        self.assertEqual(check["state"], "error")

    def test_secure_boot_and_conflicts(self):
        self.kernel(self.RUNNING, module=False)
        self.put("usr/lib/x86_64-linux-gnu/libnvidia-ml.so.620.70.10")
        self.put(nv.SECURE_BOOT_VAR.replace("/", os.sep))
        with open(os.path.join(self.root, nv.SECURE_BOOT_VAR), "wb") as f:
            f.write(b"\x06\x00\x00\x00\x01")
        self.put("sys/module/nvidiafb/refcnt", "0\n")
        checks = self.by_id()
        self.assertTrue(checks["secure_boot"]["data"]["enabled"])
        self.assertEqual(checks["secure_boot"]["state"], "warning")
        self.assertEqual(checks["conflicts"]["data"]["modules"], ["nvidiafb"])

    def test_debian_module_names(self):
        base = "lib/modules/%s/" % self.RUNNING
        self.put(base + "modules.dep",
                 "updates/dkms/nvidia-current.ko.xz:\n"
                 "updates/dkms/nvidia-current-uvm.ko.xz:\n")
        self.assertTrue(nv.has_nvidia_module(self.root, self.RUNNING))
        for helper_only in ("nvidia-uvm.ko", "nvidia-current-modeset.ko",
                            "nvidia-drm.ko.zst", "nvidiafb.ko",
                            "nvidia-wmi-ec-backlight.ko.xz"):
            self.put(base + "modules.dep", "kernel/x/%s:\n" % helper_only)
            self.assertFalse(nv.has_nvidia_module(self.root, self.RUNNING),
                             helper_only)
        for name in ("nvidia-current-open.ko", "nvidia-tesla-535.ko.xz",
                     "nvidia-legacy-390xx.ko"):
            self.put(base + "modules.dep", "updates/dkms/%s:\n" % name)
            self.assertTrue(nv.has_nvidia_module(self.root, self.RUNNING),
                            name)

    def test_module_found_without_modules_dep(self):
        self.put("boot/vmlinuz-%s" % self.RUNNING)
        self.put("lib/modules/%s/updates/dkms/nvidia.ko.zst" % self.RUNNING)
        self.assertTrue(nv.has_nvidia_module(self.root, self.RUNNING))


class ChecksDue(unittest.TestCase):
    def test_every_ten_minutes(self):
        self.assertFalse(nv.checks_due(1000, 900, None, None, 5, 5))
        self.assertTrue(nv.checks_due(1600, 1000, None, None, 5, 5))

    def test_new_error(self):
        self.assertTrue(nv.checks_due(1000, 990, "gone", None, 5, 5))

    def test_package_change(self):
        # Install driver without a restart: the checks must not wait
        # ten minutes to see the new module.
        self.assertTrue(nv.checks_due(1000, 990, None, None, 6, 5))

    def test_stamp(self):
        with tempfile.NamedTemporaryFile() as f:
            self.assertEqual(nv.packages_stamp(f.name),
                             os.stat(f.name).st_mtime_ns)
        self.assertIsNone(nv.packages_stamp("/nonexistent/status"))


class RunSmi(unittest.TestCase):
    def setUp(self):
        import tempfile
        self._tmp = tempfile.TemporaryDirectory()
        self.smi = os.path.join(self._tmp.name, "nvidia-smi")
        self.saved = (nv.NVIDIA_SMI, nv.SMI_TIMEOUT, nv._stuck)
        nv.NVIDIA_SMI, nv.SMI_TIMEOUT, nv._stuck = self.smi, 1, None

    def tearDown(self):
        if nv._stuck is not None:
            nv._stuck.kill()
            nv._stuck.wait()
        nv.NVIDIA_SMI, nv.SMI_TIMEOUT, nv._stuck = self.saved
        self._tmp.cleanup()

    def script(self, text):
        with open(self.smi, "w") as f:
            f.write("#!/bin/sh\n" + text)
        os.chmod(self.smi, 0o755)

    def test_hang_gives_plain_words(self):
        self.script("exec sleep 30\n")
        data, error = nv.run_smi()
        self.assertIsNone(data)
        self.assertEqual(error, "nvidia-smi did not answer within 1 seconds")
        self.assertNotIn("'", error)

    def test_failure_and_missing(self):
        self.script("echo 'No devices were found'; exit 6\n")
        self.assertEqual(nv.run_smi(), (None, "No devices were found"))
        os.unlink(self.smi)
        self.assertEqual(nv.run_smi(), (None, "nvidia-smi is not installed"))


    def test_samples_added_by_bus_id(self):
        xml = os.path.join(FIXTURES, "rtx2000ada-idle-620.xml")
        txt = os.path.join(FIXTURES, "rtx2000ada-samples-620.txt")
        self.script('case "$2" in -x) cat "%s";; -d) cat "%s";; esac\n'
                    % (xml, txt))
        data, error = nv.run_smi()
        self.assertIsNone(error)
        self.assertEqual(data["gpus"][0]["recent"], {
            "seconds": 14, "gpu": {"max": 14, "avg": 1},
            "encoder": {"max": 21, "avg": 1},
            "decoder": {"max": 35, "avg": 3}})

    def test_reading_kept_without_samples(self):
        xml = os.path.join(FIXTURES, "rtx2000ada-idle-620.xml")
        self.script('[ "$2" = -x ] && cat "%s" || exit 2\n' % xml)
        data, error = nv.run_smi()
        self.assertIsNone(error)
        self.assertEqual(data["gpus"][0]["recent"], {})
        self.assertEqual(data["gpus"][0]["utilization"]["gpu"], 0)


class Samples(unittest.TestCase):
    def test_two_gpus_and_not_available(self):
        text = ("GPU 00000000:01:00.0\n"
                "    GPU Utilization Samples\n"
                "        Duration : 13.98 sec\n"
                "        Max : 40 %\n"
                "        Avg : 12 %\n"
                "    ENC Utilization Samples\n"
                "        Duration : N/A\n"
                "        Max : N/A\n"
                "        Avg : N/A\n"
                "    Processes : None\n"
                "        Max : 99 %\n"
                "GPU 00000000:02:00.0\n"
                "    DEC Utilization Samples\n"
                "        Max : 7 %\n"
                "        Avg : 1 %\n")
        self.assertEqual(nv.parse_samples(text), {
            "00000000:01:00.0": {"seconds": 13.98,
                                 "gpu": {"max": 40, "avg": 12}},
            "00000000:02:00.0": {"decoder": {"max": 7, "avg": 1}}})

    def test_not_a_report(self):
        self.assertEqual(nv.parse_samples("No devices were found"), {})


class Config(unittest.TestCase):
    def test_defaults_and_clamping(self):
        import tempfile
        with tempfile.NamedTemporaryFile("w", suffix=".json") as f:
            f.write('{"interval": 1, "tempmargin": 99, "notify": "yes", '
                    '"notifyxid": false, "interval2": 3}')
            f.flush()
            config = nv.load_config(f.name)
        self.assertEqual(config["interval"], 5)
        self.assertEqual(config["tempmargin"], 30)
        self.assertFalse(config["notify"])      # not a boolean: default
        self.assertFalse(config["notifyxid"])
        self.assertNotIn("interval2", config)
        self.assertEqual(nv.load_config("/nonexistent"), nv.DEFAULTS)


class Temperature(unittest.TestCase):
    def test_limit_rule(self):
        t = nv.temperature_state({"gpu": 90, "limit_margin": 4,
                                  "slowdown": None}, 5)
        self.assertEqual((t["rule"], t["hot"]), ("limit", True))
        t = nv.temperature_state({"gpu": 43, "limit_margin": 53}, 5)
        self.assertFalse(t["hot"])

    def test_slowdown_rule(self):
        t = nv.temperature_state({"gpu": 90, "limit_margin": None,
                                  "slowdown": 95}, 5)
        self.assertEqual((t["rule"], t["warn_at"], t["hot"]),
                         ("slowdown", 90, True))

    def test_fixed_rule(self):
        t = nv.temperature_state({"gpu": 84, "limit_margin": None,
                                  "slowdown": None}, 5)
        self.assertEqual((t["rule"], t["warn_at"], t["hot"]),
                         ("fixed", 85, False))
        self.assertFalse(nv.temperature_state({"gpu": None}, 5)["hot"])


class FollowerParsing(unittest.TestCase):
    def setUp(self):
        import threading
        self.f = nv.XidFollower(threading.Event())

    def entry(self, message, ts=1000000):
        import json
        return json.dumps({"MESSAGE": message,
                           "__REALTIME_TIMESTAMP": str(ts)}).encode()

    def test_gpu_at_then_xid(self):
        self.f.handle(self.entry("NVRM: GPU at PCI:0000:0f:00: "
                                 "GPU-00000000-1111-2222-3333-444444444444"))
        self.f.handle(self.entry("NVRM: Xid (PCI:0000:0f:00): 79, GPU has "
                                 "fallen off the bus.", 5000000))
        self.f.handle(self.entry("usb 1-1: new device"))
        new = self.f.take_new()
        self.assertEqual(len(new), 1)
        self.assertEqual(new[0]["uuid"],
                         "GPU-00000000-1111-2222-3333-444444444444")
        self.assertEqual((new[0]["time"], new[0]["severity"]),
                         (5, "attention"))
        self.assertEqual(self.f.take_new(), [])
        self.assertNotIn("time_us", self.f.recent()[0])

    def test_forged_lines_are_ignored(self):
        self.f.handle(self.entry(
            "process 'x' launched './NVRM: Xid (PCI:0000:01:00): 79, x' "
            "with NULL argv: empty string added"))
        self.assertEqual(self.f.take_new(), [])

    def test_bus_map_is_bounded(self):
        for n in range(nv.MAX_BUSES + 20):
            self.f.handle(self.entry(
                "NVRM: GPU at PCI:%04x:01:00: "
                "GPU-00000000-1111-2222-3333-444444444444" % n))
        self.assertEqual(len(self.f.bus_uuid), nv.MAX_BUSES)

    def test_restart_carries_on_after_the_last_entry(self):
        import json
        self.assertIsNone(self.f.cursor)
        self.f.handle(json.dumps({"MESSAGE": "usb 1-1: new device",
                                  "__CURSOR": "s=ab;i=12;b=cd"}).encode())
        self.f.handle(json.dumps({"MESSAGE": "x",
                                  "__CURSOR": "--evil option"}).encode())
        self.assertEqual(self.f.cursor, "s=ab;i=12;b=cd")

    def test_binary_message_and_garbage(self):
        message = list(b"NVRM: Xid (0000:01:00): 13, bad \xff name")
        self.f.handle(self.entry(message))
        self.f.handle(b"not json")
        self.f.handle(b"[1, 2]")
        self.assertEqual([e["xid"] for e in self.f.take_new()], [13])

    def test_name_from_smi_bus(self):
        xids = nv.name_xid_gpus([{"bus": "0:0f:00", "uuid": None}],
                                [{"bus_id": "00000000:0F:00.0",
                                  "uuid": "GPU-x"}])
        self.assertEqual(xids[0]["uuid"], "GPU-x")


class NotifierRules(unittest.TestCase):
    def setUp(self):
        import tempfile
        self._tmp = tempfile.TemporaryDirectory()
        self.outbox = os.path.join(self._tmp.name, "outbox")
        self.config = dict(nv.DEFAULTS, notify=True)

    def tearDown(self):
        self._tmp.cleanup()

    def notifier(self, state=None, boot="boot-1", now_us=0):
        return nv.Notifier(self.config, state if state is not None else {},
                           boot, now_us, outbox=self.outbox)

    def mails(self):
        import json
        if not os.path.isdir(self.outbox):
            return []
        result = []
        for name in sorted(os.listdir(self.outbox)):
            with open(os.path.join(self.outbox, name)) as f:
                result.append(json.load(f)["subject"])
            os.unlink(os.path.join(self.outbox, name))
        return result

    @staticmethod
    def status(temp=40, margin=50, error=None):
        gpu = {"index": 0, "name": "Test GPU", "uuid": "GPU-1",
               "temperature": nv.temperature_state(
                   {"gpu": temp, "limit_margin": margin}, 5)}
        return {"gpus": [] if error else [gpu], "error": error,
                "error_text": "gone" if error else None}

    def test_hot_once_then_cool_after_hold(self):
        n = self.notifier()
        n.update(self.status(92, 3), [], [], 100)
        n.update(self.status(93, 2), [], [], 110)
        self.assertEqual(len(self.mails()), 1)
        n.update(self.status(60, 30), [], [], 200)
        n.update(self.status(92, 3), [], [], 250)   # back before 5 min
        self.assertEqual(self.mails(), [])
        n.update(self.status(60, 30), [], [], 300)
        n.update(self.status(60, 30), [], [], 300 + nv.COOL_SECONDS)
        self.assertEqual(len(self.mails()), 1)      # back to normal

    def test_restart_does_not_mail_again(self):
        n = self.notifier()
        n.update(self.status(92, 3), [], [], 100)
        self.assertEqual(len(self.mails()), 1)
        n2 = self.notifier(state=n.state)
        n2.update(self.status(92, 3), [], [], 120)
        self.assertEqual(self.mails(), [])

    def test_driver_problem_once_per_boot(self):
        check = [{"id": "running_kernel", "state": "error",
                  "data": {"kernel": "7.1.0-1-pve"}}]
        n = self.notifier()
        n.update(self.status(), check, [], 1)
        n.update(self.status(), check, [], 2)
        self.assertEqual(len(self.mails()), 1)
        n2 = self.notifier(state=n.state, boot="boot-2")
        n2.update(self.status(), check, [], 3)
        self.assertEqual(len(self.mails()), 1)

    def test_no_mail_without_a_driver(self):
        check = [{"id": "driver_installed", "state": "warning",
                  "data": {"loaded": False}}]
        n = self.notifier()
        n.update(self.status(error="not_loaded"), check, [], 1)
        self.assertEqual(self.mails(), [])

    def test_missing_kernel_once_ever(self):
        check = [{"id": "other_kernels", "state": "warning",
                  "data": {"kernels": ["7.1.0-1-pve"],
                           "missing": ["7.1.0-1-pve"],
                           "headers_missing": ["7.1.0-1-pve"]}}]
        n = self.notifier()
        n.update(self.status(), check, [], 1)
        self.assertEqual(self.mails(),
                         ["NVIDIA driver missing for kernel 7.1.0-1-pve"])
        n2 = self.notifier(state=n.state, boot="boot-2")
        n2.update(self.status(), check, [], 2)
        self.assertEqual(self.mails(), [])

    def xid(self, code, time_us):
        return {"xid": code, "time_us": time_us, "text": "t"}

    def test_xid_first_now_then_hourly_with_count(self):
        n = self.notifier(now_us=0)
        n.update(self.status(), [], [self.xid(13, 10)], 1000)
        self.assertEqual(self.mails(), ["NVIDIA GPU error: Xid 13"])
        n.update(self.status(), [], [self.xid(13, 20), self.xid(13, 30)],
                 1100)
        self.assertEqual(self.mails(), [])
        n.update(self.status(), [], [], 1000 + nv.XID_REPEAT_SECONDS)
        self.assertEqual(self.mails(), ["NVIDIA GPU error: Xid 13 (2 times)"])

    def test_xid_mails_are_limited_per_hour(self):
        n = self.notifier(now_us=0)
        # Many different program errors, then one that needs attention.
        events = [self.xid(code, 10 + code) for code in range(100, 130)]
        events.append(self.xid(79, 1000))
        n.update(self.status(), [], events, 1000)
        mails = self.mails()
        self.assertEqual(len(mails), nv.MAX_XID_MAILS)
        self.assertEqual(mails.count("NVIDIA GPU error: Xid 79"), 1)
        n.update(self.status(), [], [], 2000)
        self.assertEqual(self.mails(), [])
        # The rest go out once the hour is over, not lost.
        n.update(self.status(), [], [], 1000 + nv.XID_REPEAT_SECONDS)
        self.assertEqual(len(self.mails()), nv.MAX_XID_MAILS)

    def test_unwritable_outbox_does_not_stop_xids(self):
        with open(self.outbox, "w") as f:      # a file, not a directory
            f.write("")
        n = self.notifier(now_us=0)
        n.update(self.status(92, 3), [], [self.xid(79, 10)], 1000)
        self.assertIn("79", n.state["xid_last_sent"])

    def test_old_xids_not_mailed_on_first_run(self):
        n = self.notifier(now_us=5000)
        n.update(self.status(), [], [self.xid(79, 4000)], 1)
        self.assertEqual(self.mails(), [])

    def test_xids_from_early_boot_mailed_after_reboot(self):
        n = self.notifier(state={"boot_id": "boot-1", "active": []},
                          boot="boot-2", now_us=5000)
        n.update(self.status(), [], [self.xid(79, 4000)], 1)
        self.assertEqual(len(self.mails()), 1)

    def test_nothing_queued_when_notifications_off(self):
        self.config["notify"] = False
        n = self.notifier()
        n.update(self.status(92, 3), [], [self.xid(79, 10)], 1)
        self.assertEqual(self.mails(), [])
        self.assertIn("hot:GPU-1", n.state["active"])

    def test_gpu_lost(self):
        n = self.notifier()
        n.update(self.status(error="smi_failed"), [], [], 1)
        n.update(self.status(error="smi_failed"), [], [], 2)
        n.update(self.status(), [], [], 3)
        self.assertEqual(self.mails(), ["NVIDIA GPU not responding",
                                        "NVIDIA GPU responding again"])


class SendMail(unittest.TestCase):
    def setUp(self):
        import tempfile
        self._tmp = tempfile.TemporaryDirectory()
        d = self._tmp.name
        self.outbox = os.path.join(d, "outbox")
        os.makedirs(self.outbox)
        self.config = os.path.join(d, "config.json")
        with open(self.config, "w") as f:
            f.write('{"notify": true}')
        self.captured = os.path.join(d, "mail.txt")
        self.sendmail = os.path.join(d, "sendmail")
        with open(self.sendmail, "w") as f:
            f.write("#!/bin/sh\necho \"$@\" > '%s.args'\ncat >> '%s'\n"
                    % (self.captured, self.captured))
        os.chmod(self.sendmail, 0o755)

    def tearDown(self):
        self._tmp.cleanup()

    def queue(self, name, data):
        import json
        with open(os.path.join(self.outbox, name), "w") as f:
            f.write(json.dumps(data) if not isinstance(data, str) else data)

    def send(self):
        nv.send_mail(self.outbox, self.config, self.sendmail)
        try:
            with open(self.captured) as f:
                return f.read()
        except FileNotFoundError:
            return ""

    def test_fixed_headers_and_cleanup(self):
        self.queue("1-1.json", {"subject": "Hot\nBcc: x@example.com",
                                "body": "line\n.\nmore"})
        mail = self.send()
        self.assertIn("To: root\n", mail)
        self.assertNotIn("\nBcc:", mail)
        self.assertIn("Subject: [", mail)
        self.assertIn("\n.\n", mail)       # sendmail -i keeps a lone dot
        with open(self.captured + ".args") as f:
            self.assertEqual(f.read().split(), ["-i", "--", "root"])
        self.assertEqual(os.listdir(self.outbox), [])

    def test_symlinks_and_junk_are_removed_unsent(self):
        os.symlink(self.config, os.path.join(self.outbox, "2-1.json"))
        self.queue("3-1.json", "{not json")
        self.queue("4-1.json", "x" * (nv.MAX_MAIL_FILE + 10))
        self.queue("other.txt", "{}")
        os.mkdir(os.path.join(self.outbox, "a-directory"))
        self.assertEqual(self.send(), "")
        # Nothing is left, or the path unit would start again and again.
        self.assertEqual(os.listdir(self.outbox), [])
        self.assertTrue(os.path.isfile(self.config))   # the link's target

    def test_directory_with_files_is_removed(self):
        sub = os.path.join(self.outbox, "a-directory")
        os.makedirs(os.path.join(sub, "deeper"))
        with open(os.path.join(sub, "deeper", "x"), "w") as f:
            f.write("x")
        os.symlink(self.config, os.path.join(sub, "link"))
        self.send()
        self.assertEqual(os.listdir(self.outbox), [])
        self.assertTrue(os.path.isfile(self.config))   # the link's target

    def test_mails_per_run_are_limited(self):
        for n in range(nv.MAX_MAILS_PER_RUN + 5):
            self.queue("%d-1.json" % (n + 1), {"subject": "s", "body": "b"})
        mail = self.send()
        self.assertEqual(mail.count("To: root"), nv.MAX_MAILS_PER_RUN)
        self.assertEqual(os.listdir(self.outbox), [])

    def test_linked_outbox_is_not_followed(self):
        import shutil
        elsewhere = os.path.join(self._tmp.name, "elsewhere")
        os.makedirs(elsewhere)
        with open(os.path.join(elsewhere, "1-1.json"), "w") as f:
            f.write('{"subject": "s", "body": "b"}')
        shutil.rmtree(self.outbox)
        os.symlink(elsewhere, self.outbox)
        self.assertEqual(self.send(), "")
        self.assertEqual(os.listdir(elsewhere), ["1-1.json"])

    def test_off_means_dropped(self):
        with open(self.config, "w") as f:
            f.write('{"notify": false}')
        self.queue("1-1.json", {"subject": "s", "body": "b"})
        self.assertEqual(self.send(), "")
        self.assertEqual(os.listdir(self.outbox), [])


if __name__ == "__main__":
    unittest.main()
