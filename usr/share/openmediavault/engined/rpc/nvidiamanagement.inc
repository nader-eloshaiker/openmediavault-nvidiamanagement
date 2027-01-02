<?php
/**
 * This file is part of openmediavault-nvidiamanagement.
 *
 * openmediavault-nvidiamanagement is free software: you can redistribute it
 * and/or modify it under the terms of the GNU General Public License as
 * published by the Free Software Foundation, either version 3 of the
 * License, or any later version.
 *
 * openmediavault-nvidiamanagement is distributed in the hope that it will be
 * useful, but WITHOUT ANY WARRANTY; without even the implied warranty of
 * MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the GNU General
 * Public License for more details.
 *
 * You should have received a copy of the GNU General Public License along
 * with openmediavault-nvidiamanagement. If not, see
 * <http://www.gnu.org/licenses/>.
 */

/**
 * NVIDIA GPU status for the web UI. Everything comes from the status file
 * nvidiamgmtd writes; this service only words it. Every method is for
 * administrators only: the process list names programs and containers,
 * and nothing here is meant for other users.
 */
class OMVRpcServiceNvidiaManagement extends \OMV\Rpc\ServiceAbstract
{
	const STATUS_FILE = "/run/nvidiamgmtd/status.json";
	const STATUS_MAX_BYTES = 8388608;
	const DRIVER_HELPER = "/usr/sbin/nvidiamgmt-driver";
	const SETTINGS = ["enable", "interval", "tempmargin", "notifytemp",
		"notifyxid", "notifydriver"];

	public function getName()
	{
		return "NvidiaManagement";
	}

	public function initialize()
	{
		$this->registerMethod("getSettings");
		$this->registerMethod("setSettings");
		$this->registerMethod("getGpus");
		$this->registerMethod("getGauges");
		$this->registerMethod("getLive");
		$this->registerMethod("getOverview");
		$this->registerMethod("getDetails");
		$this->registerMethod("getProcesses");
		$this->registerMethod("getHealth");
		$this->registerMethod("getEvents");
		$this->registerMethod("getDriver");
		$this->registerMethod("installDriver");
		$this->registerMethod("removeDriver");
	}

	/**
	 * Notifications page: the settings plus two read-only lines saying what
	 * the temperature warning means right now and whether mail is sent.
	 */
	public function getSettings($params, $context)
	{
		$this->validateMethodContext($context, ["role" => OMV_ROLE_ADMINISTRATOR]);
		$db = \OMV\Config\Database::getInstance();
		$result = $db->getAssoc("conf.service.nvidiamanagement");
		$status = $this->readStatus();
		$lines = [];
		foreach ($status['gpus'] ?? [] as $gpu) {
			$lines[] = sprintf("GPU %d: %s", $gpu['index'] ?? 0,
				$this->temperatureText($gpu['temperature'] ?? []));
		}
		$result['tempnow'] = empty($lines) ?
			gettext("No reading yet.") : implode("; ", $lines);
		$result['notifystate'] = $this->notifyState();
		return $result;
	}

	public function setSettings($params, $context)
	{
		$this->validateMethodContext($context, ["role" => OMV_ROLE_ADMINISTRATOR]);
		$this->validateMethodParams($params, "rpc.nvidiamanagement.setsettings");
		$db = \OMV\Config\Database::getInstance();
		$object = $db->get("conf.service.nvidiamanagement");
		// Only the known fields; the schema validator allows extra keys.
		$object->setAssoc(array_intersect_key($params,
			array_flip(self::SETTINGS)));
		$db->set($object);
		return $object->getAssoc();
	}

	/**
	 * The GPUs, for selectors: {uuid, index, name, busid}.
	 */
	public function getGpus($params, $context)
	{
		$this->validateMethodContext($context, ["role" => OMV_ROLE_ADMINISTRATOR]);
		return array_map(function($gpu) {
			return ["uuid" => (string)($gpu['uuid'] ?? ""),
				"index" => (int)($gpu['index'] ?? 0),
				"name" => (string)($gpu['name'] ?? ""),
				"busid" => (string)($gpu['bus_id'] ?? "")];
		}, $this->readStatus()['gpus'] ?? []);
	}

	/**
	 * Dashboard gauges: flat values of the first GPU, null without one.
	 */
	public function getGauges($params, $context)
	{
		$this->validateMethodContext($context, ["role" => OMV_ROLE_ADMINISTRATOR]);
		$gpu = ($this->readStatus()['gpus'] ?? [])[0] ?? [];
		$mem = $gpu['memory'] ?? [];
		$power = $gpu['power'] ?? [];
		$percent = function($part, $whole) {
			return (is_numeric($part) && is_numeric($whole) && $whole > 0) ?
				round(100 * $part / $whole, 1) : null;
		};
		$num = function($value) {
			return is_numeric($value) ? $value : null;
		};
		$busy = function($key) use ($gpu) {
			return self::busy($gpu, $key)[0];
		};
		return [
			"load" => $busy("gpu"),
			"memory" => $percent($mem['used'] ?? null, $mem['total'] ?? null),
			"temperature" => $num($gpu['temperature']['gpu'] ?? null),
			"power" => $percent($power['draw'] ?? null, $power['limit'] ?? null),
			"encoder" => $busy("encoder"),
			"decoder" => $busy("decoder")
		];
	}

	/**
	 * Dashboard live charts: one row per GPU, {gpu, name, load, memory %,
	 * encoder, decoder, temperature, power %}, plain numbers or null
	 * without a reading. gpu ("GPU 0") names the row for the chart's
	 * selector. Reads only the status file, like getGauges.
	 */
	public function getLive($params, $context)
	{
		$this->validateMethodContext($context, ["role" => OMV_ROLE_ADMINISTRATOR]);
		$round = function($value) {
			return $value === null ? null : round($value, 1);
		};
		return array_map(function($gpu) use ($round) {
			$mem = $gpu['memory'] ?? [];
			$power = $gpu['power'] ?? [];
			$temp = $gpu['temperature']['gpu'] ?? null;
			return [
				"gpu" => sprintf(gettext("GPU %d"), $gpu['index'] ?? 0),
				"name" => (string)($gpu['name'] ?? ""),
				"load" => self::busy($gpu, "gpu")[0],
				"memory" => $round(self::percent($mem['used'] ?? null,
					$mem['total'] ?? null)),
				"encoder" => self::busy($gpu, "encoder")[0],
				"decoder" => self::busy($gpu, "decoder")[0],
				"temperature" => is_numeric($temp) ? $temp : null,
				"power" => $round(self::percent($power['draw'] ?? null,
					$power['limit'] ?? null))
			];
		}, $this->readStatus()['gpus'] ?? []);
	}

	/**
	 * Overview page and summary widget: one row per reading and GPU, drawn
	 * as a bar: {gpu, reading, label, level (0-100), text, warn}. label is
	 * a short name of the reading for the narrow widget, with the GPU in
	 * front when there is more than one. warn is the level at which the
	 * bar turns to the warning colour, 0 for never. The bar text goes
	 * through the workbench template engine, which escapes it, so it holds
	 * no apostrophes or other characters that would show as entities.
	 */
	public function getOverview($params, $context)
	{
		$this->validateMethodContext($context, ["role" => OMV_ROLE_ADMINISTRATOR]);
		$status = $this->readStatus();
		$rows = [];
		$noReading = gettext("No reading");
		if (empty($status['gpus'])) {
			// The problem can quote nvidia-smi: keep it out of the bar
			// text, which goes through a template, and in a plain column.
			$problem = $this->problemText($status);
			return [["gpu" => "", "reading" => $problem, "label" => $problem,
				"level" => 0, "text" => $noReading, "warn" => 0]];
		}
		$several = count($status['gpus']) > 1;
		foreach ($status['gpus'] as $gpu) {
			$label = sprintf(gettext("GPU %d"), $gpu['index'] ?? 0);
			$add = function($reading, $level, $text, $warn = 0, $short = null)
					use (&$rows, $label, $noReading, $several) {
				$known = is_numeric($level);
				$short = $short ?? $reading;
				$rows[] = ["gpu" => $label, "reading" => $reading,
					"label" => $several ? "{$label}: {$short}" : $short,
					"level" => $known ? max(0, min(100, round($level, 1))) : 0,
					"text" => ($known && $text !== "") ? $text : $noReading,
					"warn" => $warn];
			};
			$mem = $gpu['memory'] ?? [];
			$temp = $gpu['temperature'] ?? [];
			$power = $gpu['power'] ?? [];
			[$level, $text] = self::busy($gpu, "gpu");
			$add(gettext("Load"), $level, $text);
			$add(gettext("Memory"),
				self::percent($mem['used'] ?? null, $mem['total'] ?? null),
				is_numeric($mem['total'] ?? null) ?
					sprintf(gettext("%s of %s"), self::mib($mem['used'] ?? null),
						self::mib($mem['total'])) : "", 95);
			[$level, $text] = $this->temperatureBar($temp);
			// The bar warns exactly when a notification would be sent.
			$add(gettext("Temperature"), $level, $text,
				empty($temp['hot']) ? 0 : 0.01);
			$add(gettext("Power"),
				self::percent($power['draw'] ?? null, $power['limit'] ?? null),
				is_numeric($power['limit'] ?? null) ?
					sprintf(gettext("%s of %s"), self::unit($power['draw'] ?? null, "W", 0),
						self::unit($power['limit'], "W", 0)) :
					self::unit($power['draw'] ?? null, "W", 0));
			[$level, $text] = self::busy($gpu, "encoder");
			$add(gettext("Video encoder (NVENC)"), $level, $text, 0, gettext("Encoder"));
			[$level, $text] = self::busy($gpu, "decoder");
			$add(gettext("Video decoder (NVDEC)"), $level, $text, 0, gettext("Decoder"));
			if (is_numeric($gpu['fan'] ?? null)) {
				$add(gettext("Fan"), $gpu['fan'], self::unit($gpu['fan'], "%"));
			}
		}
		return $rows;
	}

	/**
	 * Temperature as a share of the highest temperature the card allows
	 * (its own limit, else its slowdown point, else the fixed 85 °C), and
	 * the text for the bar.
	 */
	private function temperatureBar(array $temp)
	{
		$now = $temp['gpu'] ?? null;
		if (!is_numeric($now)) {
			return [null, ""];
		}
		$nowText = self::unit($now, "°C", 0);
		switch ($temp['rule'] ?? "") {
		case "limit":
			if (is_numeric($temp['limit_margin'] ?? null)) {
				return [self::percent($now, $now + $temp['limit_margin']),
					sprintf(gettext("%s, %s °C to the limit"),
						$nowText, round($temp['limit_margin']))];
			}
			break;
		case "slowdown":
			if (is_numeric($temp['slowdown'] ?? null)) {
				return [self::percent($now, $temp['slowdown']),
					sprintf(gettext("%s, slows down at %s °C"),
						$nowText, $temp['slowdown'])];
			}
			break;
		}
		return [self::percent($now, 85), $nowText];
	}

	/**
	 * Details page: rows {gpu, group, property, value} for every GPU.
	 */
	public function getDetails($params, $context)
	{
		$this->validateMethodContext($context, ["role" => OMV_ROLE_ADMINISTRATOR]);
		$status = $this->readStatus();
		$rows = [];
		if (empty($status['gpus'])) {
			return [["gpu" => "", "group" => gettext("Monitoring"),
				"property" => gettext("State"),
				"value" => self::cell(null, $this->problemText($status))]];
		}
		$driverCheck = $this->check($status, "driver_loaded");
		foreach ($status['gpus'] as $gpu) {
			$label = sprintf(gettext("GPU %d"), $gpu['index'] ?? 0);
			// With a level (0-100) the value is drawn as a bar.
			$add = function($group, $property, $value, $level = null)
					use (&$rows, $label) {
				if ($value !== null && $value !== "") {
					$rows[] = ["gpu" => $label, "group" => $group,
						"property" => $property,
						"value" => self::cell($level, (string)$value)];
				}
			};
			$card = gettext("Card");
			$add($card, gettext("Name"), $gpu['name'] ?? null);
			$add($card, gettext("Architecture"), $gpu['architecture'] ?? null);
			$add($card, gettext("Bus address"), $gpu['bus_id'] ?? null);
			$add($card, gettext("GPU ID (UUID)"), $gpu['uuid'] ?? null);
			$add($card, gettext("Serial number"), $gpu['serial'] ?? null);
			$add($card, gettext("Video BIOS"), $gpu['vbios'] ?? null);

			$driver = gettext("Driver");
			$add($driver, gettext("Driver version"), $status['driver'] ?? null);
			$add($driver, gettext("CUDA version"), $status['cuda'] ?? null);
			$open = $driverCheck['data']['open'] ?? null;
			if ($open !== null) {
				$add($driver, gettext("Kernel module"), $open ?
					gettext("Open source (open kernel modules)") :
					gettext("Proprietary"));
			}
			$add($driver, gettext("GPU firmware (GSP)"), $gpu['gsp_firmware'] ?? null);
			$add($driver, gettext("Persistence mode"),
				self::onOff($gpu['persistence'] ?? null));
			$add($driver, gettext("Compute mode"),
				self::computeMode($gpu['compute_mode'] ?? null));

			$load = gettext("Load");
			$use = $gpu['utilization'] ?? [];
			$add($load, gettext("GPU"), self::unit($use['gpu'] ?? null, "%"),
				$use['gpu'] ?? null);
			$add($load, gettext("Memory controller"),
				self::unit($use['memory'] ?? null, "%"), $use['memory'] ?? null);
			$add($load, gettext("Performance state"),
				self::pstate($gpu['pstate'] ?? null));
			$add($load, gettext("Programs using the GPU"),
				count($gpu['processes'] ?? []));

			$video = gettext("Video engines");
			$add($video, gettext("Encoder (NVENC)"), self::unit($use['encoder'] ?? null, "%"),
				$use['encoder'] ?? null);
			$add($video, gettext("Decoder (NVDEC)"), self::unit($use['decoder'] ?? null, "%"),
				$use['decoder'] ?? null);
			$enc = $gpu['encoder'] ?? [];
			if (is_numeric($enc['sessions'] ?? null) && $enc['sessions'] > 0) {
				$add($video, gettext("Encoding sessions"), sprintf(
					gettext("%d, average %s frames per second"),
					$enc['sessions'], $enc['fps'] ?? "?"));
			}

			$memory = gettext("Memory");
			$mem = $gpu['memory'] ?? [];
			$add($memory, gettext("Used"), self::memoryText($mem['used'] ?? null,
				$mem['total'] ?? null),
				self::percent($mem['used'] ?? null, $mem['total'] ?? null));
			$add($memory, gettext("Reserved by the driver"),
				self::mib($mem['reserved'] ?? null));

			$heat = gettext("Temperature");
			$temp = $gpu['temperature'] ?? [];
			$add($heat, gettext("GPU"), self::unit($temp['gpu'] ?? null, "°C", 0),
				$this->temperatureBar($temp)[0]);
			$add($heat, gettext("Memory"), self::unit($temp['memory'] ?? null, "°C", 0));
			$add($heat, gettext("Warning"), $this->temperatureText($temp));
			$add($heat, gettext("Fan aims for"), self::unit($temp['target'] ?? null, "°C", 0));
			$add($heat, gettext("Slows down at"), self::unit($temp['slowdown'] ?? null, "°C", 0));
			$add($heat, gettext("Shuts down at"), self::unit($temp['shutdown'] ?? null, "°C", 0));
			$add($heat, gettext("Fan"), self::unit($gpu['fan'] ?? null, "%"),
				$gpu['fan'] ?? null);

			$powerGroup = gettext("Power");
			$power = $gpu['power'] ?? [];
			$add($powerGroup, gettext("Drawing now"), is_numeric($power['limit'] ?? null) ?
				sprintf(gettext("%s of %s"), self::unit($power['draw'] ?? null, "W", 1),
					self::unit($power['limit'], "W", 0)) :
				self::unit($power['draw'] ?? null, "W", 1),
				self::percent($power['draw'] ?? null, $power['limit'] ?? null));
			$add($powerGroup, gettext("Limit"), self::unit($power['limit'] ?? null, "W", 0));
			$add($powerGroup, gettext("Default limit"), self::unit($power['default'] ?? null, "W", 0));
			if (is_numeric($power['min'] ?? null) && is_numeric($power['max'] ?? null)) {
				$add($powerGroup, gettext("Limit can be set between"),
					sprintf(gettext("%s and %s W"), round($power['min']),
						round($power['max'])));
			}

			$clocks = gettext("Clock speeds");
			$now = $gpu['clocks'] ?? [];
			$max = $gpu['max_clocks'] ?? [];
			foreach (["graphics" => gettext("Graphics"),
					"memory" => gettext("Memory"),
					"video" => gettext("Video")] as $key => $name) {
				$add($clocks, $name, self::clockText($now[$key] ?? null,
					$max[$key] ?? null),
					self::percent($now[$key] ?? null, $max[$key] ?? null));
			}

			$link = gettext("PCIe link");
			$pcie = $gpu['pcie'] ?? [];
			$idle = in_array("gpu_idle", $gpu['reasons'] ?? [], TRUE);
			$add($link, gettext("Running at"), self::pcieText($pcie['gen'] ?? null,
				$pcie['width'] ?? null) . (($idle && ($pcie['gen'] ?? 0) <
				($pcie['gen_max'] ?? 0)) ? " " . gettext("(slower while idle, to save power)") : ""));
			$capable = self::pcieText($pcie['gen_max'] ?? null, $pcie['width_max'] ?? null);
			if (is_numeric($pcie['gen_card'] ?? null) &&
					$pcie['gen_card'] > ($pcie['gen_max'] ?? 0)) {
				$capable .= " " . sprintf(gettext("(the card itself can do PCIe %d.0)"),
					$pcie['gen_card']);
			}
			$add($link, gettext("Fastest in this slot"), $capable);

			$add(gettext("Clock limits"), gettext("Why the GPU is not at full speed"),
				self::reasonsText($gpu['reasons'] ?? []));

			$ecc = $gpu['ecc'] ?? [];
			if (!empty($ecc['current'])) {
				$value = self::onOff($ecc['current']);
				if (!empty($ecc['pending']) && $ecc['pending'] !== $ecc['current']) {
					$value .= " " . sprintf(gettext("(%s after the next restart)"),
						self::onOff($ecc['pending']));
				}
				$add(gettext("Memory error correction"), gettext("ECC"), $value);
			}
			if (!empty($gpu['mig'])) {
				$add(gettext("Partitioning"), gettext("Multi-Instance GPU (MIG)"),
					self::onOff($gpu['mig']));
			}
		}
		return $rows;
	}

	/**
	 * Programs page and widget: rows {gpu, pid, program, container,
	 * project, memory}. Program, container and project names are untrusted
	 * text: the pages show them only in `text` cells, never as HTML.
	 */
	public function getProcesses($params, $context)
	{
		$this->validateMethodContext($context, ["role" => OMV_ROLE_ADMINISTRATOR]);
		$gpus = $this->readStatus()['gpus'] ?? [];
		$ids = ["docker" => [], "podman" => []];
		foreach ($gpus as $gpu) {
			foreach ($gpu['processes'] ?? [] as $process) {
				$runtime = $process['container']['runtime'] ?? "";
				$id = $process['container']['id'] ?? "";
				if (isset($ids[$runtime]) && self::isContainerId($id)) {
					$ids[$runtime][$id] = TRUE;
				}
			}
		}
		$names = array_merge($this->containerNames("docker", array_keys($ids['docker'])),
			$this->containerNames("podman", array_keys($ids['podman'])));
		$rows = [];
		foreach ($gpus as $gpu) {
			foreach ($gpu['processes'] ?? [] as $process) {
				$container = $process['container'] ?? null;
				$id = $container['id'] ?? "";
				$known = self::isContainerId($id) ? ($names[$id] ?? null) : null;
				switch ($container['runtime'] ?? NULL) {
				case NULL:
					$where = gettext("(the program has ended)");
					break;
				case "host":
					$where = !empty($id) ? sprintf(gettext("Host (%s)"), $id) :
						gettext("Host");
					break;
				case "kubernetes":
					$where = sprintf(gettext("Kubernetes container %s"),
						substr($id, 0, 12));
					break;
				default:
					$where = $known ? $known['name'] : sprintf(
						gettext("%s container %s"), ucfirst($container['runtime']),
						substr($id, 0, 12));
				}
				$rows[] = [
					"gpu" => sprintf(gettext("GPU %d"), $gpu['index'] ?? 0),
					"pid" => (int)($process['pid'] ?? 0),
					"program" => (string)($process['name'] ?? ""),
					"file" => basename((string)($process['name'] ?? "")),
					"container" => $where,
					"project" => $known['project'] ?? "",
					"memory" => self::mib($process['memory'] ?? null) ?:
						gettext("Not reported"),
					"memorybar" => self::cell(self::percent(
						$process['memory'] ?? null,
						$gpu['memory']['total'] ?? null),
						self::mib($process['memory'] ?? null) ?:
							gettext("Not reported"))
				];
			}
		}
		return $rows;
	}

	/**
	 * Health page: rows {check, state, detail}; state is ok, warning, error
	 * or info.
	 */
	public function getHealth($params, $context)
	{
		$this->validateMethodContext($context, ["role" => OMV_ROLE_ADMINISTRATOR]);
		$status = $this->readStatus();
		$rows = [];
		$problem = $this->problemText($status);
		$rows[] = ["check" => gettext("Monitoring"),
			"state" => $problem === "" ? "ok" : ((empty($status) ||
				!empty($this->check($status, "driver_installed"))) ? "warning" : "error"),
			"detail" => $problem === "" ? sprintf(gettext("Reading every %d seconds."),
				$status['interval'] ?? 0) : $problem];
		foreach ($status['checks'] ?? [] as $check) {
			$row = $this->checkRow($check);
			if ($row !== null) {
				$rows[] = $row;
			}
		}
		return $rows;
	}

	/**
	 * Recent Xid errors of this boot, newest first: rows {time, gpu, xid,
	 * severity, meaning, text}.
	 */
	public function getEvents($params, $context)
	{
		$this->validateMethodContext($context, ["role" => OMV_ROLE_ADMINISTRATOR]);
		$status = $this->readStatus();
		$byUuid = [];
		foreach ($status['gpus'] ?? [] as $gpu) {
			$byUuid[$gpu['uuid'] ?? ""] = sprintf(gettext("GPU %d"), $gpu['index'] ?? 0);
		}
		$severities = ["program" => gettext("A program's error"),
			"attention" => gettext("Needs attention"),
			"info" => gettext("Information")];
		$rows = [];
		foreach (array_reverse($status['xids'] ?? []) as $event) {
			$rows[] = [
				"time" => (int)($event['time'] ?? 0),
				"gpu" => $byUuid[$event['uuid'] ?? ""] ?? (string)($event['bus'] ?? ""),
				"xid" => (int)($event['xid'] ?? 0),
				"severity" => $severities[$event['severity'] ?? ""] ?? "",
				"meaning" => (string)($event['meaning'] ?? ""),
				"text" => (string)($event['text'] ?? "")
			];
		}
		return $rows;
	}

	/**
	 * Driver page (a form): {rows, caninstall, canremove}. rows are
	 * {item, state, detail} for its table; the two flags switch the
	 * Install driver and Remove driver buttons on or off, with the same
	 * rules installDriver and removeDriver check. Everything comes from
	 * `nvidiamgmt-driver plan`, which only reads. The plugin makes no
	 * judgement about the cards: it names them and links to NVIDIA's list,
	 * and NVIDIA's own tool decides when the owner clicks Install.
	 */
	public function getDriver($params, $context)
	{
		$this->validateMethodContext($context, ["role" => OMV_ROLE_ADMINISTRATOR]);
		$plan = $this->driverPlan();
		$rows = [];
		$add = function ($item, $state, $detail) use (&$rows) {
			$rows[] = ["item" => $item, "state" => $state, "detail" => $detail];
		};
		foreach ($plan['cards'] ?? [] as $i => $card) {
			$add(sprintf(gettext("Card %d"), $i + 1), "info",
				sprintf(gettext("%s, hardware ID %s"),
					(string)($card['name'] ?? ""), (string)($card['id'] ?? "")));
		}
		$add(gettext("Supported cards"), "info",
			gettext("GTX 16, RTX 20 and newer. To look up your card's hardware ID, click Supported cards below the table: it opens NVIDIA's list. NVIDIA's own tool checks the card when you click Install driver; if it is not supported, the plugin undoes its changes."));
		$status = $this->readStatus();
		$loaded = $this->check($status, "driver_loaded");
		$version = (($loaded['state'] ?? "") === "ok") ?
			(string)($loaded['data']['version'] ?? "") : "";
		$record = $plan['record'] ?? [];
		switch ($plan['state'] ?? "") {
		case "ours":
			$add(gettext("Driver"), "ok", $version !== "" ?
				sprintf(gettext("Installed by this plugin, version %s is running. OMV's Update Management keeps it up to date; restart the NAS after a driver update."), $version) :
				gettext("Installed by this plugin. Restart the NAS to start using it: user menu (top right) > Reboot."));
			break;
		case "ours_incomplete":
			$add(gettext("Driver"), "warning",
				gettext("An install by this plugin did not finish. Click Remove driver to clean up, then try again."));
			break;
		case "other":
			$add(gettext("Driver"), "info", $version !== "" ?
				sprintf(gettext("Version %s, installed another way (by hand, NVIDIA's installer or NVIDIA's package source). This plugin leaves it alone."), $version) :
				gettext("Installed another way (by hand, NVIDIA's installer or NVIDIA's package source). This plugin leaves it alone."));
			break;
		default:
			$add(gettext("Driver"), "info", empty($plan['loaded']) ?
				gettext("Not installed.") :
				gettext("Not installed. The removed driver stays in use until the NAS restarts: user menu (top right) > Reboot."));
		}
		// One row for each button: a greyed-out button does not say why.
		$blocked = !empty($plan['blockers']);
		switch ($plan['state'] ?? "") {
		case "none":
			$add(gettext("Install driver"), $blocked ? "error" : "ok", $blocked ?
				gettext("Not possible yet: see the rows marked \"In the way\" below.") :
				gettext("Ready. Click Install driver."));
			$add(gettext("Remove driver"), "info",
				gettext("Not available: no driver is installed."));
			break;
		case "ours":
			$add(gettext("Install driver"), "info",
				gettext("Not needed: this plugin installed the driver."));
			$add(gettext("Remove driver"), "ok",
				gettext("Available. Removes the driver and package source that this plugin installed."));
			break;
		case "ours_incomplete":
			$add(gettext("Install driver"), "info",
				gettext("Not available until you click Remove driver to clean up."));
			$add(gettext("Remove driver"), "warning",
				gettext("Click Remove driver to clean up the install that did not finish."));
			break;
		default:
			$add(gettext("Install driver"), "info",
				gettext("Not available: a driver is already installed another way."));
			$add(gettext("Remove driver"), "info",
				gettext("Not available: this plugin did not install the driver."));
		}
		foreach ($plan['kernels'] ?? [] as $kernel) {
			$name = sprintf($kernel['running'] ? gettext("Kernel %s (running)") :
				gettext("Kernel %s"), (string)($kernel['kernel'] ?? ""));
			if (!empty($kernel['module'])) {
				$add($name, "ok", gettext("The driver is built for this kernel."));
			} else {
				$add($name, "info", [
					"installed" => gettext("No driver yet. The files to build it are installed."),
					"available" => gettext("No driver yet. The files to build it will be installed with the driver."),
					"missing" => gettext("No driver, and the files to build one are not available.")
				][$kernel['headers'] ?? "missing"] ?? "");
			}
		}
		foreach ($plan['blockers'] ?? [] as $blocker) {
			if (in_array($blocker['id'] ?? "", ["installed", "other_driver"], TRUE)) {
				continue;
			}
			$add(gettext("In the way"), "error", $this->driverText($blocker));
		}
		foreach ($plan['warnings'] ?? [] as $warning) {
			$add(gettext("Note"), "warning", $this->driverText($warning));
		}
		$state = $plan['state'] ?? "";
		return [
			"rows" => $rows,
			"caninstall" => $state === "none" && empty($plan['blockers']),
			"canremove" => in_array($state, ["ours", "ours_incomplete"], TRUE)
		];
	}

	/**
	 * Install the driver as a background task (OMV's task dialog shows the
	 * output). Refused before starting if anything is in the way.
	 */
	public function installDriver($params, $context)
	{
		$this->validateMethodContext($context, ["role" => OMV_ROLE_ADMINISTRATOR]);
		\OMV\System\Apt::assertNotLocked();
		$plan = $this->driverPlan();
		if (!empty($plan['blockers'])) {
			throw new \OMV\Exception("%s", implode(" ", array_map(
				function ($blocker) {
					return $this->driverText($blocker);
				}, $plan['blockers'])));
		}
		return $this->driverTask("install");
	}

	/**
	 * Remove a driver this plugin installed, as a background task.
	 */
	public function removeDriver($params, $context)
	{
		$this->validateMethodContext($context, ["role" => OMV_ROLE_ADMINISTRATOR]);
		\OMV\System\Apt::assertNotLocked();
		$plan = $this->driverPlan();
		if (!in_array($plan['state'] ?? "", ["ours", "ours_incomplete"], TRUE)) {
			throw new \OMV\Exception("%s", gettext("This plugin did not install the driver, so it does not remove it."));
		}
		return $this->driverTask("remove");
	}

	private function driverTask($action)
	{
		return $this->execBgProc(function ($bgStatusFilename, $bgOutputFilename) use ($action) {
			$cmd = new \OMV\System\Process(array_map("escapeshellarg",
				[self::DRIVER_HELPER, $action]));
			$cmd->setRedirect2to1();
			if (0 !== ($exitStatus = $this->exec($cmd, $output, $bgOutputFilename))) {
				throw new \OMV\ExecException($cmd, $output, $exitStatus);
			}
			return $output;
		});
	}

	/**
	 * The helper's read-only plan as an array.
	 */
	private function driverPlan()
	{
		$cmd = new \OMV\System\Process(array_map("escapeshellarg",
			[self::DRIVER_HELPER, "plan"]));
		$cmd->setQuiet(TRUE);
		$cmd->setRedirect2toFile("/dev/null");
		$cmd->execute($output, $exitStatus);
		$plan = json_decode(implode("\n", $output), TRUE);
		if (!is_array($plan) || ($plan['version'] ?? 0) !== 1 ||
				isset($plan['error'])) {
			throw new \OMV\Exception(gettext("Could not check the driver: %s"),
				is_array($plan) ? (string)($plan['error'] ?? "") :
				gettext("no answer from the helper."));
		}
		return $plan;
	}

	/**
	 * A blocker or warning from the plan, in words.
	 */
	private function driverText(array $item)
	{
		$data = $item['data'] ?? [];
		switch ($item['id'] ?? "") {
		case "other_driver":
			return gettext("A driver is already installed another way. The plugin does not install over it.");
		case "installed":
			return gettext("The driver is already installed by this plugin.");
		case "no_card":
			return gettext("No NVIDIA card found.");
		case "architecture":
			return sprintf(gettext("Only for 64-bit PC systems (amd64); this NAS is %s."),
				(string)($data['arch'] ?? "?"));
		case "debian_release":
			return gettext("Needs openmediavault 8 on Debian 13.");
		case "secure_boot":
			return gettext("Secure Boot is on. The driver would not load until its key is confirmed on the NAS's own screen and keyboard. Turn Secure Boot off in the firmware settings, or install the driver by hand.");
		case "space":
			return sprintf(gettext("Not enough free space on the system disk: %d MB free, %d MB needed."),
				(int)($data['free_mb'] ?? 0), (int)($data['needed_mb'] ?? 0));
		case "unapplied_changes":
			return gettext("openmediavault has changes that are not applied yet. Apply or undo them first.");
		case "headers_running":
			return sprintf(gettext("The files to build the driver for the running kernel are not available (package %s). For the Proxmox kernel, its package source must be on."),
				(string)($data['package'] ?? "?"));
		case "headers_other":
			return sprintf(gettext("Kernel %s: the files to build the driver are not available, so the GPU will not work if the NAS starts with that kernel. Consider removing that kernel."),
				(string)($data['kernel'] ?? "?"));
		}
		return (string)($item['id'] ?? "");
	}

	/**
	 * The daemon's status, or [] if it is missing, unreadable or older
	 * than three readings (then the daemon is not running).
	 */
	private function readStatus()
	{
		if (!is_file(self::STATUS_FILE) ||
				filesize(self::STATUS_FILE) > self::STATUS_MAX_BYTES) {
			return [];
		}
		$status = json_decode(@file_get_contents(self::STATUS_FILE), TRUE);
		if (!is_array($status) || ($status['version'] ?? 0) !== 1) {
			return [];
		}
		$maxAge = max(30, 3 * (int)($status['interval'] ?? 10));
		if (time() - (int)($status['timestamp'] ?? 0) > $maxAge) {
			return [];
		}
		return $status;
	}

	/**
	 * Why there is no GPU reading, in words; "" if there is one.
	 */
	private function problemText(array $status)
	{
		if (empty($status)) {
			$db = \OMV\Config\Database::getInstance();
			return $db->get("conf.service.nvidiamanagement")->get("enable") ?
				gettext("Monitoring is not running. Click Apply if a change is pending, or check the service on Diagnostics > Services.") :
				gettext("Monitoring is off. Turn it on at System > NVIDIA GPU > Notifications.");
		}
		switch ($status['error'] ?? NULL) {
		case "not_loaded":
			return empty($this->check($status, "driver_installed")) ?
				gettext("The NVIDIA driver is not loaded. See System > NVIDIA GPU > Health.") :
				gettext("No NVIDIA driver is installed. See System > NVIDIA GPU > Driver.");
		case "smi_failed":
			return sprintf(gettext("The GPU does not answer: %s"),
				$status['error_text'] ?? "");
		}
		return empty($status['gpus']) ? gettext("No NVIDIA GPU found.") : "";
	}

	private function check(array $status, $id)
	{
		foreach ($status['checks'] ?? [] as $check) {
			if (($check['id'] ?? "") === $id) {
				return $check;
			}
		}
		return [];
	}

	private function checkRow(array $check)
	{
		$data = $check['data'] ?? [];
		$state = in_array($check['state'] ?? "", ["ok", "warning", "error", "info"],
			TRUE) ? $check['state'] : "info";
		$ok = $state === "ok";
		switch ($check['id'] ?? "") {
		case "driver_installed":
			$name = gettext("NVIDIA driver");
			$detail = empty($data['loaded']) ?
				gettext("Not installed. To install it, go to System > NVIDIA GPU > Driver.") :
				gettext("Removed. It stays in use until the NAS restarts: user menu (top right) > Reboot.");
			break;
		case "driver_loaded":
			$name = gettext("NVIDIA driver");
			$detail = $ok ? sprintf(gettext("Loaded, version %s."), $data['version'] ?? "?") :
				gettext("Not loaded. Install the NVIDIA driver, or restart the NAS if it was just installed.");
			break;
		case "version_match":
			$name = gettext("Driver versions match");
			$detail = $ok ? gettext("The kernel module and the driver programs are the same version.") :
				sprintf(gettext("The loaded kernel module is %s but the installed driver is %s. Restart the NAS to finish the driver update."),
					$data['module'] ?? "?", $data['library'] ?? "?");
			break;
		case "running_kernel":
			$name = gettext("Driver built for this kernel");
			$detail = $ok ? sprintf(gettext("Yes, for kernel %s."), $data['kernel'] ?? "?") :
				sprintf(gettext("No driver module for the running kernel %s. Install that kernel's headers (proxmox-headers-… or linux-headers-…) and reinstall the NVIDIA kernel module package so DKMS builds it, then restart."),
					$data['kernel'] ?? "?");
			break;
		case "other_kernels":
			$name = gettext("Driver built for the other kernels");
			if (empty($data['kernels'])) {
				$detail = gettext("No other kernel is installed.");
			} else if ($ok) {
				$detail = sprintf(gettext("Yes, for %s."), implode(", ", $data['kernels']));
			} else {
				$detail = sprintf(gettext("No driver module for %s. If the NAS restarts into that kernel, the GPU will not work."),
					implode(", ", $data['missing'] ?? []));
				if (!empty($data['headers_missing'])) {
					$detail .= " " . sprintf(gettext("Its kernel headers are missing too (%s)."),
						implode(", ", $data['headers_missing']));
				}
			}
			break;
		case "secure_boot":
			$name = gettext("Secure Boot");
			$enabled = $data['enabled'] ?? null;
			$detail = $enabled === null ? gettext("Not used (the NAS starts in legacy BIOS mode, or it is unknown).") :
				($enabled ? ($state === "warning" ?
					gettext("On, and the driver is not loaded: the module is probably not signed with a key enrolled in the firmware (MOK).") :
					gettext("On. The driver module is signed and loaded.")) :
				gettext("Off."));
			break;
		case "conflicts":
			$name = gettext("Conflicting drivers");
			$detail = $ok ? gettext("None loaded.") :
				sprintf(gettext("Also loaded: %s. These older drivers for NVIDIA cards can get in the way of NVIDIA's driver. NVIDIA recommends blocking them (a blacklist file in /etc/modprobe.d)."),
					implode(", ", $data['modules'] ?? []));
			break;
		case "persistence":
			$name = gettext("Persistence mode");
			$detail = $ok ? gettext("On: the driver stays ready between readings.") :
				gettext("Off: each reading starts the driver up again, which is slow and keeps the GPU from settling. Enable the nvidia-persistenced service.");
			break;
		case "gpu_reachable":
			$name = gettext("GPU answers");
			$detail = sprintf(gettext("No: %s"), $data['text'] ?? "");
			break;
		default:
			return null;
		}
		return ["check" => $name, "state" => $state, "detail" => $detail];
	}

	private function temperatureText(array $temp)
	{
		switch ($temp['rule'] ?? "") {
		case "limit":
			return sprintf(gettext("%s °C below the card's temperature limit (warns at %d °C below)"),
				$temp['limit_margin'] ?? "?", $this->margin());
		case "slowdown":
			return sprintf(gettext("At %s °C (%d °C before the card slows down)"),
				$temp['warn_at'] ?? "?", $this->margin());
		case "fixed":
			return sprintf(gettext("At %s °C (the card does not report its limits)"),
				$temp['warn_at'] ?? "?");
		}
		return "";
	}

	private function margin()
	{
		$db = \OMV\Config\Database::getInstance();
		return (int)$db->get("conf.service.nvidiamanagement")->get("tempmargin");
	}

	private function notifyState()
	{
		$db = \OMV\Config\Database::getInstance();
		if (!$db->get("conf.system.notification.email")->get("enable")) {
			return gettext("Not sent: email notifications are off (System > Notification > Settings).");
		}
		$events = $db->getByFilter("conf.system.notification.notification", [
			"operator" => "stringEquals", "arg0" => "id",
			"arg1" => "nvidiamanagement"]);
		if (empty($events) || !$events[0]->get("enable")) {
			return gettext("Not sent: tick \"NVIDIA GPU\" in System > Notification > Events.");
		}
		return gettext("Sent by email.");
	}

	private static function isContainerId($id)
	{
		return is_string($id) && 1 === preg_match('/^[0-9a-f]{64}$/', $id);
	}

	/**
	 * Container names and compose projects for validated IDs:
	 * [id => {name, project}]. Every argument is escaped, constants too,
	 * because \OMV\System\Process joins them into a shell command line.
	 */
	private function containerNames($tool, array $ids)
	{
		$ids = array_values(array_filter($ids, [self::class, "isContainerId"]));
		if (empty($ids) || !in_array($tool, ["docker", "podman"], TRUE) ||
				!is_executable("/usr/bin/" . $tool)) {
			return [];
		}
		// One JSON array per container: a label can hold a newline, and
		// with plain text it could start a line that names another
		// container.
		$format = '[{{json .Id}},{{json .Name}},{{json .Config.Labels}}]';
		$args = array_merge(["/usr/bin/timeout", "5", "/usr/bin/" . $tool,
			"inspect", "--type", "container", "--format", $format], $ids);
		$wanted = array_flip($ids);
		$cmd = new \OMV\System\Process(array_map("escapeshellarg", $args));
		$cmd->setQuiet(TRUE);
		$cmd->setRedirect2toFile("/dev/null");
		try {
			// Exits non-zero if one container is gone; the rest still print.
			$cmd->execute($output, $exitStatus);
		} catch (\Exception $e) {
			return [];
		}
		$names = [];
		foreach ($output as $line) {
			$row = json_decode(trim($line), TRUE);
			if (!is_array($row) || count($row) !== 3 ||
					!is_string($row[0]) || !is_string($row[1])) {
				continue;
			}
			[$id, $name, $labels] = $row;
			// Only the containers asked for, and the first answer for each.
			if (!isset($wanted[$id]) || isset($names[$id])) {
				continue;
			}
			$project = is_array($labels) ?
				($labels["com.docker.compose.project"] ?? "") : "";
			$names[$id] = [
				"name" => self::oneLine(ltrim($name, "/")),
				"project" => is_string($project) ? self::oneLine($project) : ""
			];
		}
		return $names;
	}

	/**
	 * Untrusted text as one short line: no control characters.
	 */
	private static function oneLine($text)
	{
		return mb_substr(trim(preg_replace('/[\x00-\x1f\x7f]+/u', " ",
			(string)$text) ?? ""), 0, 128);
	}

	/**
	 * How busy the GPU, encoder or decoder ($key) is, as [level, text]:
	 * the peak over the driver's recent samples (about the last 14
	 * seconds) when the daemon has them, else the single reading. A single
	 * reading misses work done in short bursts, such as Plex transcoding a
	 * few seconds ahead and then waiting.
	 */
	private static function busy(array $gpu, $key)
	{
		$max = $gpu['recent'][$key]['max'] ?? null;
		$avg = $gpu['recent'][$key]['avg'] ?? null;
		if (is_numeric($max) && is_numeric($avg)) {
			return [$max, sprintf(gettext("Peak %s, average %s"),
				self::unit($max, "%"), self::unit($avg, "%"))];
		}
		$now = $gpu['utilization'][$key] ?? null;
		return [is_numeric($now) ? $now : null, self::unit($now, "%")];
	}

	private static function unit($value, $unit, $decimals = null)
	{
		if (!is_numeric($value)) {
			return "";
		}
		if ($decimals !== null) {
			$value = round($value, $decimals);
		}
		return $unit === "%" ? "{$value} %" : "{$value} {$unit}";
	}

	/**
	 * A cell of a shapeShifter column: a bar with its text when the level
	 * is known, else plain text. Both are shown by Angular data binding,
	 * not through a template, so any text is safe here and shown as is.
	 */
	private static function cell($level, $text)
	{
		if (is_numeric($level)) {
			return ["type" => "progressBar",
				"value" => max(0, min(100, round($level, 1))),
				"text" => $text];
		}
		return ["type" => "placeholder", "value" => $text];
	}

	private static function percent($part, $whole)
	{
		return (is_numeric($part) && is_numeric($whole) && $whole > 0) ?
			100 * $part / $whole : null;
	}

	private static function mib($value)
	{
		if (!is_numeric($value)) {
			return "";
		}
		return $value >= 1024 ? sprintf(gettext("%s GiB"), round($value / 1024, 1)) :
			sprintf(gettext("%d MiB"), $value);
	}

	private static function memoryText($used, $total)
	{
		if (!is_numeric($used) || !is_numeric($total) || $total <= 0) {
			return self::mib($used);
		}
		return sprintf(gettext("%s of %s (%d %%)"), self::mib($used),
			self::mib($total), round(100 * $used / $total));
	}

	private static function clockText($now, $max)
	{
		if (!is_numeric($now)) {
			return "";
		}
		return is_numeric($max) ? sprintf(gettext("%d MHz (up to %d MHz)"), $now, $max) :
			sprintf(gettext("%d MHz"), $now);
	}

	private static function pcieText($gen, $width)
	{
		if (!is_numeric($gen)) {
			return "";
		}
		return is_numeric($width) ? sprintf("PCIe %d.0 x%d", $gen, $width) :
			sprintf("PCIe %d.0", $gen);
	}

	private static function pstate($pstate)
	{
		if (!is_string($pstate) || !preg_match('/^P(\d{1,2})$/', $pstate, $m)) {
			return "";
		}
		if ((int)$m[1] === 0) {
			return gettext("P0 (full performance)");
		}
		return (int)$m[1] >= 8 ? sprintf(gettext("%s (saving power)"), $pstate) :
			$pstate;
	}

	private static function onOff($value)
	{
		$map = ["Enabled" => gettext("On"), "Disabled" => gettext("Off")];
		return is_string($value) ? ($map[$value] ?? $value) : null;
	}

	private static function computeMode($mode)
	{
		$map = ["Default" => gettext("Shared (several programs at once)"),
			"Exclusive_Process" => gettext("One program at a time"),
			"Prohibited" => gettext("No programs allowed")];
		return is_string($mode) ? ($map[$mode] ?? $mode) : null;
	}

	private static function reasonsText(array $reasons)
	{
		$words = [
			"gpu_idle" => gettext("Idle (normal)"),
			"applications_clocks_setting" => gettext("Clocks set by a program"),
			"sw_power_cap" => gettext("Power limit reached"),
			"hw_slowdown" => gettext("Hardware slowdown (too hot, or a power problem)"),
			"hw_thermal_slowdown" => gettext("Too hot (hardware)"),
			"hw_power_brake_slowdown" => gettext("Power brake from the system"),
			"sync_boost" => gettext("Kept in step with another GPU"),
			"sw_thermal_slowdown" => gettext("Too hot (driver)"),
			"display_clocks_setting" => gettext("Display clock setting"),
			"board_limit" => gettext("Board limit"),
			"reliability" => gettext("Reliability limit")
		];
		if (empty($reasons)) {
			return gettext("Nothing is holding it back.");
		}
		return implode(", ", array_map(function($key) use ($words) {
			return $words[$key] ?? str_replace("_", " ", (string)$key);
		}, $reasons));
	}
}
