"""A small, standard-library-only hardware information viewer."""

import ctypes
import datetime
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import messagebox, ttk


UNAVAILABLE = "Unavailable on this system"


def read_text(path):
    """Read a sysfs/procfs value, returning an empty string when unavailable."""
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as file:
            return file.read().strip()
    except (OSError, UnicodeError):
        return ""


def mac_sysctl_value(name):
    if sys.platform != "darwin":
        return ""
    try:
        result = subprocess.run(
            ["sysctl", "-n", name],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return result.stdout.strip() if result.returncode == 0 else ""


def run_command(command, timeout=5):
    """Run a read-only system command and return its standard output."""
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return result.stdout.strip() if result.returncode == 0 else ""


def windows_wmi_query(class_name):
    """Query WMI through PowerShell without adding a Python dependency."""
    if os.name != "nt":
        return []
    command = [
        "powershell.exe",
        "-NoProfile",
        "-NonInteractive",
        "-Command",
        "Get-CimInstance {} | Select-Object * | ConvertTo-Json -Compress".format(
            class_name
        ),
    ]
    output = run_command(command, timeout=8)
    if not output:
        return []
    try:
        data = json.loads(output)
    except ValueError:
        return []
    if isinstance(data, dict):
        return [data]
    if isinstance(data, list):
        return data
    return []


def windows_wmi_value(class_name, property_name):
    records = windows_wmi_query(class_name)
    values = []
    for record in records:
        value = record.get(property_name)
        if value not in (None, ""):
            values.append(str(value).strip())
    return values


def format_windows_datetime(value):
    if not value:
        return ""
    value = str(value).strip()
    match = re.fullmatch(r"/Date\((-?\d+)([+-]\d{4})?\)/", value)
    if match:
        try:
            timestamp = int(match.group(1)) / 1000
            return datetime.datetime.fromtimestamp(
                timestamp, datetime.timezone.utc
            ).astimezone().strftime("%Y-%m-%d %H:%M")
        except (OverflowError, OSError, ValueError):
            return value
    try:
        return datetime.datetime.fromisoformat(value).strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return value


def linux_cpu_name():
    for line in read_text("/proc/cpuinfo").splitlines():
        if line.lower().startswith(("model name", "hardware", "processor")):
            value = line.partition(":")[2].strip()
            if value and not value.isdigit():
                return value
    return ""


def cpu_details():
    name = platform.processor() or linux_cpu_name()
    logical_count = os.cpu_count()
    physical_count = ""
    manufacturer = ""
    clock_speed = ""
    socket = ""
    cache = ""

    if sys.platform == "darwin":
        name = mac_sysctl_value("machdep.cpu.brand_string") or name
        physical_count = mac_sysctl_value("hw.physicalcpu")
        logical_count = mac_sysctl_value("hw.logicalcpu") or logical_count
        cache = mac_sysctl_value("hw.l3cache")

    if sys.platform.startswith("linux"):
        cpuinfo = read_text("/proc/cpuinfo")
        pairs = set()
        physical_id = None
        core_id = None
        for line in cpuinfo.splitlines() + [""]:
            if not line.strip():
                if physical_id is not None and core_id is not None:
                    pairs.add((physical_id, core_id))
                physical_id = None
                core_id = None
            elif ":" in line:
                key, value = (part.strip() for part in line.split(":", 1))
                if key == "physical id":
                    physical_id = value
                elif key == "core id":
                    core_id = value
                elif key.lower() == "model name" and not name:
                    name = value
                elif key.lower() == "cpu mhz" and not clock_speed:
                    clock_speed = value
        if pairs:
            physical_count = str(len(pairs))

    if os.name == "nt":
        try:
            import winreg

            key_path = (
                r"HARDWARE\DESCRIPTION\System\CentralProcessor\0"
            )
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key_path) as key:
                name = winreg.QueryValueEx(key, "ProcessorNameString")[0].strip()
                try:
                    physical_count = str(
                        winreg.QueryValueEx(key, "NumberOfCores")[0]
                    )
                except OSError:
                    pass
                try:
                    clock_speed = str(
                        winreg.QueryValueEx(key, "~MHz")[0]
                    )
                except OSError:
                    pass
        except (ImportError, OSError):
            pass

        processor = windows_wmi_query("Win32_Processor")
        if processor:
            first = processor[0]
            name = str(first.get("Name", name)).strip() or name
            manufacturer = str(first.get("Manufacturer", "")).strip()
            physical_count = str(first.get("NumberOfCores", physical_count))
            logical_count = first.get(
                "NumberOfLogicalProcessors", logical_count
            )
            clock_speed = str(first.get("MaxClockSpeed", clock_speed))
            socket = str(first.get("SocketDesignation", "")).strip()

    if not name:
        name = UNAVAILABLE

    details = {
        "Processor": name,
        "Manufacturer": manufacturer or UNAVAILABLE,
        "Architecture": platform.machine() or UNAVAILABLE,
        "Logical processors": str(logical_count) if logical_count else UNAVAILABLE,
        "Physical cores": physical_count or UNAVAILABLE,
        "Maximum clock speed": "{} MHz".format(clock_speed) if clock_speed else UNAVAILABLE,
        "Socket": socket or UNAVAILABLE,
        "L3 cache": cache or UNAVAILABLE,
    }
    return details


def memory_details():
    total = available = 0
    swap_total = swap_free = 0
    modules = []

    if os.name == "nt":
        class MemoryStatus(ctypes.Structure):
            _fields_ = [
                ("length", ctypes.c_ulong),
                ("memory_load", ctypes.c_ulong),
                ("total_phys", ctypes.c_ulonglong),
                ("avail_phys", ctypes.c_ulonglong),
                ("total_page_file", ctypes.c_ulonglong),
                ("avail_page_file", ctypes.c_ulonglong),
                ("total_virtual", ctypes.c_ulonglong),
                ("avail_virtual", ctypes.c_ulonglong),
                ("avail_extended_virtual", ctypes.c_ulonglong),
            ]

        status = MemoryStatus()
        status.length = ctypes.sizeof(status)
        try:
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                total = status.total_phys
                available = status.avail_phys
        except (AttributeError, OSError):
            pass

        for index, module in enumerate(windows_wmi_query("Win32_PhysicalMemory"), 1):
            capacity = module.get("Capacity")
            speed = module.get("Speed")
            configured_speed = module.get("ConfiguredClockSpeed")
            details = []
            if capacity:
                details.append(format_bytes(int(capacity)))
            if module.get("Manufacturer"):
                details.append(str(module["Manufacturer"]))
            if module.get("PartNumber"):
                details.append(str(module["PartNumber"]).strip())
            if configured_speed or speed:
                details.append("{} MT/s".format(configured_speed or speed))
            if module.get("DeviceLocator"):
                details.append(str(module["DeviceLocator"]))
            modules.append("DIMM {}: {}".format(index, ", ".join(details)))

        page_files = windows_wmi_query("Win32_PageFileUsage")
        if page_files:
            allocated = sum(int(item.get("AllocatedBaseSize", 0)) for item in page_files)
            swap_total = allocated * 1024 * 1024
            swap_free = swap_total
    elif sys.platform.startswith("linux"):
        values = {}
        for line in read_text("/proc/meminfo").splitlines():
            match = re.match(r"^([A-Za-z]+):\s+(\d+)\s+kB", line)
            if match:
                values[match.group(1)] = int(match.group(2)) * 1024
        total = values.get("MemTotal", 0)
        available = values.get("MemAvailable", 0)
        swap_total = values.get("SwapTotal", 0)
        swap_free = values.get("SwapFree", 0)
    elif sys.platform == "darwin":
        try:
            total = int(mac_sysctl_value("hw.memsize"))
        except ValueError:
            total = 0
        try:
            page_size = os.sysconf("SC_PAGE_SIZE")
            available = os.sysconf("SC_AVPHYS_PAGES") * page_size
        except (AttributeError, OSError, ValueError):
            pass
        swap_text = mac_sysctl_value("vm.swapusage")
        match = re.search(r"total\s*=\s*([\d.]+)([MK])", swap_text)
        if match:
            multiplier = 1024 ** (2 if match.group(2) == "M" else 3)
            swap_total = int(float(match.group(1)) * multiplier)
    else:
        try:
            page_size = os.sysconf("SC_PAGE_SIZE")
            total = os.sysconf("SC_PHYS_PAGES") * page_size
            try:
                available = os.sysconf("SC_AVPHYS_PAGES") * page_size
            except (AttributeError, OSError, ValueError):
                pass
        except (AttributeError, OSError, ValueError):
            pass

    details = {
        "Installed memory": format_bytes(total) if total else UNAVAILABLE,
        "Available memory": format_bytes(available) if available else UNAVAILABLE,
        "Memory usage": "{:.1f}%".format(
            (total - available) / total * 100
        ) if total else UNAVAILABLE,
        "Swap / page file": format_bytes(swap_total) if swap_total else UNAVAILABLE,
        "Swap free": format_bytes(swap_free) if swap_total else UNAVAILABLE,
    }
    if modules:
        details["Memory modules"] = "\n".join(modules)
    else:
        details["Memory modules"] = UNAVAILABLE
    return details


def format_bytes(size):
    value = float(size)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return "{:.1f} {}".format(value, unit)
        value /= 1024


def platform_details():
    system_name = platform.system() or UNAVAILABLE
    distribution = ""
    if hasattr(platform, "freedesktop_os_release") and sys.platform.startswith("linux"):
        try:
            release = platform.freedesktop_os_release()
            distribution = release.get("PRETTY_NAME", "")
        except OSError:
            pass

    details = {
        "Operating system": distribution or system_name,
        "OS release": platform.release() or UNAVAILABLE,
        "OS version": platform.version() or UNAVAILABLE,
        "Computer name": platform.node() or UNAVAILABLE,
        "System type": platform.machine() or UNAVAILABLE,
        "Python": platform.python_version(),
    }
    if sys.platform == "darwin":
        details["Hardware model"] = mac_sysctl_value("hw.model") or UNAVAILABLE

    if os.name == "nt":
        computer = windows_wmi_query("Win32_ComputerSystem")
        if computer:
            first = computer[0]
            details["System manufacturer"] = str(
                first.get("Manufacturer", UNAVAILABLE)
            ).strip()
            details["System model"] = str(first.get("Model", UNAVAILABLE)).strip()
            memory = first.get("TotalPhysicalMemory")
            if memory:
                details["Total physical memory"] = format_bytes(int(memory))

        operating_system = windows_wmi_query("Win32_OperatingSystem")
        if operating_system:
            first = operating_system[0]
            details["OS edition"] = str(first.get("Caption", "")).strip()
            details["OS build"] = str(first.get("BuildNumber", "")).strip()
            boot_time = format_windows_datetime(first.get("LastBootUpTime"))
            if boot_time:
                details["Last boot"] = boot_time

    return details


def firmware_details():
    result = {}

    if sys.platform.startswith("linux"):
        fields = {
            "Manufacturer": "sys_vendor",
            "System model": "product_name",
            "Board manufacturer": "board_vendor",
            "Board model": "board_name",
            "BIOS version": "bios_version",
            "BIOS date": "bios_date",
        }
        for label, filename in fields.items():
            value = read_text(os.path.join("/sys/class/dmi/id", filename))
            if value:
                result[label] = value
    elif os.name == "nt":
        try:
            import winreg

            key_path = r"HARDWARE\DESCRIPTION\System\BIOS"
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key_path) as key:
                fields = {
                    "Manufacturer": "SystemManufacturer",
                    "System model": "SystemProductName",
                    "Board manufacturer": "BaseBoardManufacturer",
                    "Board model": "BaseBoardProduct",
                    "BIOS version": "BIOSVersion",
                    "BIOS date": "BIOSReleaseDate",
                }
                for label, value_name in fields.items():
                    try:
                        value = winreg.QueryValueEx(key, value_name)[0]
                        if isinstance(value, (list, tuple)):
                            value = " ".join(str(item) for item in value)
                        if value:
                            result[label] = str(value).strip()
                    except OSError:
                        continue
        except (ImportError, OSError):
            pass

        bios = windows_wmi_query("Win32_BIOS")
        if bios:
            first = bios[0]
            result["BIOS manufacturer"] = str(
                first.get("Manufacturer", result.get("Manufacturer", ""))
            ).strip()
            result["SMBIOS BIOS version"] = str(
                first.get("SMBIOSBIOSVersion", "")
            ).strip()
            release_date = format_windows_datetime(first.get("ReleaseDate"))
            if release_date:
                result["BIOS release date"] = release_date

        board = windows_wmi_query("Win32_BaseBoard")
        if board:
            first = board[0]
            result["Board manufacturer"] = str(
                first.get("Manufacturer", result.get("Board manufacturer", ""))
            ).strip()
            result["Board model"] = str(
                first.get("Product", result.get("Board model", ""))
            ).strip()
            result["Board revision"] = str(first.get("Version", "")).strip()

    if not result:
        result["Hardware identification"] = UNAVAILABLE
    return result


def windows_display_adapter_vram():
    """Read 64-bit adapter memory from the display class registry keys.

    Win32_VideoController.AdapterRAM is a 32-bit value that wraps around
    for cards with more than 4 GB of VRAM, so prefer qwMemorySize.
    """
    result = {}
    try:
        import winreg

        key_path = (
            r"SYSTEM\CurrentControlSet\Control\Class"
            r"\{4d36e968-e325-11ce-bfc1-08002be10318}"
        )
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key_path) as key:
            index = 0
            while True:
                try:
                    subkey_name = winreg.EnumKey(key, index)
                except OSError:
                    break
                index += 1
                try:
                    with winreg.OpenKey(key, subkey_name) as device_key:
                        description = winreg.QueryValueEx(
                            device_key, "DriverDesc"
                        )[0]
                        memory = None
                        try:
                            memory = winreg.QueryValueEx(
                                device_key, "HardwareInformation.qwMemorySize"
                            )[0]
                        except OSError:
                            try:
                                memory = winreg.QueryValueEx(
                                    device_key, "HardwareInformation.MemorySize"
                                )[0]
                            except OSError:
                                memory = None
                        if memory:
                            result[str(description).strip()] = int(memory)
                except OSError:
                    continue
    except (ImportError, OSError):
        pass
    return result


def graphics_details():
    devices = []

    if os.name == "nt":
        registry_vram = windows_display_adapter_vram()
        adapters = windows_wmi_query("Win32_VideoController")
        for adapter in adapters:
            name = str(adapter.get("Name", "")).strip()
            if not name:
                continue
            parts = [name]
            vram = registry_vram.get(name)
            if vram is None and adapter.get("AdapterRAM"):
                try:
                    vram = int(adapter["AdapterRAM"])
                except (TypeError, ValueError):
                    vram = None
            if vram:
                parts.append(format_bytes(vram))
            if adapter.get("DriverVersion"):
                parts.append("driver {}".format(adapter["DriverVersion"]))
            driver_date = format_windows_datetime(adapter.get("DriverDate"))
            if driver_date:
                parts.append("driver date {}".format(driver_date))
            if adapter.get("VideoProcessor"):
                parts.append(str(adapter["VideoProcessor"]))
            devices.append(", ".join(parts))

        if not devices:
            try:
                import winreg

                key_path = (
                    r"SYSTEM\CurrentControlSet\Control\Class"
                    r"\{4d36e968-e325-11ce-bfc1-08002be10318}"
                )
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key_path) as key:
                    index = 0
                    while True:
                        try:
                            subkey_name = winreg.EnumKey(key, index)
                        except OSError:
                            break
                        index += 1
                        try:
                            with winreg.OpenKey(key, subkey_name) as device_key:
                                description = winreg.QueryValueEx(
                                    device_key, "DriverDesc"
                                )[0]
                                provider = winreg.QueryValueEx(
                                    device_key, "ProviderName"
                                )[0]
                                devices.append(
                                    "{} ({})".format(description, provider)
                                    if provider
                                    else str(description)
                                )
                        except OSError:
                            continue
            except (ImportError, OSError):
                pass
    elif sys.platform.startswith("linux"):
        drm_path = "/sys/class/drm"
        try:
            entries = sorted(os.listdir(drm_path))
        except OSError:
            entries = []
        for entry in entries:
            if not re.fullmatch(r"card\d+", entry):
                continue
            device_path = os.path.join(drm_path, entry, "device")
            vendor = read_text(os.path.join(device_path, "vendor"))
            product = read_text(os.path.join(device_path, "device"))
            if vendor or product:
                identities = []
                if vendor:
                    identities.append("vendor {}".format(vendor))
                if product:
                    identities.append("device {}".format(product))
                devices.append("{} ({})".format(entry, ", ".join(identities)))
    elif sys.platform == "darwin":
        output = run_command(
            ["system_profiler", "SPDisplaysDataType", "-json"], timeout=8
        )
        if output:
            try:
                data = json.loads(output)
                displays = data.get("SPDisplaysDataType", [])
                for index, display in enumerate(displays, 1):
                    parts = [str(display.get("sppci_model", "Display"))]
                    if display.get("sppci_vendor"):
                        parts.append(str(display["sppci_vendor"]))
                    if display.get("sppci_bus"):
                        parts.append(str(display["sppci_bus"]))
                    devices.append("Adapter {}: {}".format(index, ", ".join(parts)))
            except ValueError:
                pass

    return {
        "Graphics adapter {}".format(index + 1): device
        for index, device in enumerate(devices)
    } or {"Graphics adapter": UNAVAILABLE}


def storage_details():
    roots = []
    devices = []

    if os.name == "nt":
        try:
            drive_mask = ctypes.windll.kernel32.GetLogicalDrives()
            roots = [
                "{}:\\".format(chr(ord("A") + index))
                for index in range(26)
                if drive_mask & (1 << index)
            ]
        except (AttributeError, OSError):
            roots = [os.path.abspath(os.sep)]

        for index, disk in enumerate(windows_wmi_query("Win32_DiskDrive"), 1):
            model = str(disk.get("Model", "")).strip()
            if not model:
                continue
            parts = [model]
            if disk.get("InterfaceType"):
                parts.append(str(disk["InterfaceType"]))
            if disk.get("Size"):
                try:
                    parts.append(format_bytes(int(disk["Size"])))
                except (TypeError, ValueError):
                    pass
            if disk.get("MediaType"):
                parts.append(str(disk["MediaType"]))
            devices.append("Disk {}: {}".format(index, ", ".join(parts)))
    elif sys.platform.startswith("linux"):
        ignored_types = {
            "autofs", "cgroup", "cgroup2", "debugfs", "devpts", "devtmpfs",
            "fusectl", "mqueue", "overlay", "proc", "pstore", "securityfs",
            "squashfs", "sysfs", "tmpfs",
        }
        seen = set()
        for line in read_text("/proc/mounts").splitlines():
            fields = line.split()
            if len(fields) < 3 or fields[2] in ignored_types:
                continue
            mountpoint = fields[1]
            mountpoint = re.sub(
                r"\\([0-7]{3})",
                lambda match: chr(int(match.group(1), 8)),
                mountpoint,
            )
            if mountpoint not in seen:
                seen.add(mountpoint)
                roots.append(mountpoint)

        lsblk = run_command(
            ["lsblk", "-b", "-o", "NAME,TYPE,SIZE,MODEL,MOUNTPOINT", "-n"],
            timeout=5,
        )
        for line in lsblk.splitlines():
            fields = line.split(None, 4)
            if len(fields) < 3 or fields[1] != "disk":
                continue
            name, size = fields[0], fields[2]
            model = fields[3] if len(fields) > 3 else ""
            parts = [name, format_bytes(int(size))]
            if model:
                parts.append(model)
            devices.append(", ".join(parts))
    elif sys.platform == "darwin":
        if os.path.isdir("/Volumes"):
            try:
                roots = ["/"] + [
                    os.path.join("/Volumes", name)
                    for name in os.listdir("/Volumes")
                ]
            except OSError:
                roots = ["/"]
        output = run_command(
            ["system_profiler", "SPStorageDataType", "-json"], timeout=8
        )
        if output:
            try:
                data = json.loads(output)
                for index, storage in enumerate(
                    data.get("SPStorageDataType", []), 1
                ):
                    name = str(storage.get("_name", "Storage"))
                    size = storage.get("size_in_bytes")
                    parts = [name]
                    if size:
                        parts.append(format_bytes(int(size)))
                    if storage.get("protocol"):
                        parts.append(str(storage["protocol"]))
                    if storage.get("device_model"):
                        parts.append(str(storage["device_model"]))
                    devices.append("Device {}: {}".format(index, ", ".join(parts)))
            except ValueError:
                pass
    else:
        roots = [os.path.abspath(os.sep)]

    volumes = {}
    for root in roots:
        try:
            usage = shutil.disk_usage(root)
        except OSError:
            continue
        volumes[root] = "total {}, free {}".format(
            format_bytes(usage.total), format_bytes(usage.free)
        )

    result = dict(volumes)
    if devices:
        result["Physical disks"] = "\n".join(devices)
    return result or {"Storage": UNAVAILABLE}


def sensor_details():
    temperatures = {}
    thermal_root = "/sys/class/thermal"
    try:
        zones = sorted(os.listdir(thermal_root))
    except OSError:
        zones = []

    for zone in zones:
        if not re.fullmatch(r"thermal_zone\d+", zone):
            continue
        path = os.path.join(thermal_root, zone)
        temperature = read_text(os.path.join(path, "temp"))
        if not temperature:
            continue
        try:
            celsius = int(temperature) / 1000
        except ValueError:
            continue
        label = read_text(os.path.join(path, "type")) or zone
        temperatures[label] = "{:.1f} °C".format(celsius)

    if os.name == "nt":
        for index, temperature in enumerate(
            windows_wmi_query("Win32_TemperatureProbe"), 1
        ):
            value = temperature.get("CurrentReading")
            if value is None:
                continue
            label = str(temperature.get("Description", "Sensor {}".format(index)))
            temperatures[label] = "{} °C".format(value)

    return temperatures or {"Temperature sensors": UNAVAILABLE}


def network_details():
    adapters = []

    if os.name == "nt":
        for adapter in windows_wmi_query("Win32_NetworkAdapter"):
            if not adapter.get("PhysicalAdapter"):
                continue
            name = str(adapter.get("Name", "")).strip()
            if not name:
                continue
            parts = [name]
            if adapter.get("MACAddress"):
                parts.append(str(adapter["MACAddress"]))
            speed = adapter.get("Speed")
            if speed and int(speed) < 2 ** 53:
                parts.append("{} Mbps".format(int(speed) // 1000000))
            if adapter.get("NetConnectionID"):
                parts.append(str(adapter["NetConnectionID"]))
            adapters.append(", ".join(parts))
    elif sys.platform.startswith("linux"):
        net_path = "/sys/class/net"
        try:
            interfaces = sorted(os.listdir(net_path))
        except OSError:
            interfaces = []
        for index, interface in enumerate(interfaces, 1):
            if interface == "lo":
                continue
            address = read_text(
                os.path.join(net_path, interface, "address")
            )
            speed = read_text(os.path.join(net_path, interface, "speed"))
            parts = [interface]
            if address:
                parts.append(address)
            if speed and speed.isdigit():
                parts.append("{} Mbps".format(int(speed)))
            adapters.append("Adapter {}: {}".format(index, ", ".join(parts)))
    elif sys.platform == "darwin":
        output = run_command(
            ["networksetup", "-listallhardwareports"], timeout=5
        )
        current = []
        for line in output.splitlines():
            if ":" in line:
                if current:
                    adapters.append(", ".join(current))
                current = [line.strip()]
            elif current and line.strip():
                current.append(line.strip())
        if current:
            adapters.append(", ".join(current))

    return {
        "Network adapter {}".format(index + 1): adapter
        for index, adapter in enumerate(adapters)
    } or {"Network adapter": UNAVAILABLE}


def collect_hardware_info():
    return {
        "System": {**platform_details(), **firmware_details()},
        "Processor": cpu_details(),
        "Memory": memory_details(),
        "Graphics": graphics_details(),
        "Storage": storage_details(),
        "Network": network_details(),
        "Sensors": sensor_details(),
    }


def create_app_icon(root):
    """Draw a small chip-motif icon in code; no external files needed."""
    size = 32
    image = tk.PhotoImage(width=size, height=size)
    background = "#1e2430"
    chip = "#4f8ef7"
    pin = "#9db7e8"
    core = "#ffd166"

    image.put(background, to=(0, 0, size, size))
    # Chip body.
    image.put(chip, to=(6, 6, 26, 26))
    # Core highlight.
    image.put(core, to=(12, 12, 20, 20))
    # Pins on all four sides.
    for offset in (8, 14, 20):
        image.put(pin, to=(offset, 2, offset + 3, 6))
        image.put(pin, to=(offset, 26, offset + 3, 30))
        image.put(pin, to=(2, offset, 6, offset + 3))
        image.put(pin, to=(26, offset, 30, offset + 3))

    try:
        root.iconphoto(True, image)
    except tk.TclError:
        pass
    # Keep a reference so the image is not garbage-collected.
    root.kitinspect_icon = image


class HardwareInfoApp:
    CATEGORIES = ("System", "Processor", "Memory", "Graphics", "Storage", "Network", "Sensors")

    def __init__(self, root):
        self.root = root
        self.root.title("KitInspect - Hardware Information")
        self.root.geometry("900x600")
        self.root.minsize(620, 420)
        self.data = {}
        self.refresh_job = None
        self.loading = False
        create_app_icon(root)

        header = ttk.Frame(root, padding=(12, 10))
        header.pack(fill=tk.X)
        ttk.Label(
            header, text="Hardware Information", font=("TkDefaultFont", 16, "bold")
        ).pack(side=tk.LEFT)
        self.refresh_button = ttk.Button(
            header, text="Refresh", command=self.refresh
        )
        self.refresh_button.pack(side=tk.RIGHT, padx=(8, 0))
        ttk.Button(header, text="Copy report", command=self.copy_report).pack(
            side=tk.RIGHT
        )

        self.notebook = ttk.Notebook(root)
        self.notebook.pack(fill=tk.BOTH, expand=True, padx=12, pady=(0, 8))
        self.status = tk.StringVar(value="Ready")
        ttk.Label(root, textvariable=self.status, anchor=tk.W, padding=(12, 4)).pack(
            fill=tk.X
        )

        self.build_placeholder_tabs()
        self.refresh()

    def build_placeholder_tabs(self):
        for category in self.CATEGORIES:
            frame = ttk.Frame(self.notebook, padding=8)
            frame.columnconfigure(0, weight=1)
            frame.rowconfigure(0, weight=1)

            tree = ttk.Treeview(
                frame, columns=("value",), show="tree headings", selectmode="browse"
            )
            tree.heading("#0", text="Item", anchor=tk.W)
            tree.heading("value", text="Value", anchor=tk.W)
            tree.column("#0", width=220, minwidth=140, stretch=False)
            tree.column("value", width=560, minwidth=200, stretch=True)

            y_scroll = ttk.Scrollbar(frame, orient=tk.VERTICAL, command=tree.yview)
            x_scroll = ttk.Scrollbar(frame, orient=tk.HORIZONTAL, command=tree.xview)
            tree.configure(yscrollcommand=y_scroll.set, xscrollcommand=x_scroll.set)
            tree.grid(row=0, column=0, sticky="nsew")
            y_scroll.grid(row=0, column=1, sticky="ns")
            x_scroll.grid(row=1, column=0, sticky="ew")
            tree.insert("", tk.END, text="Loading...", values=())
            self.notebook.add(frame, text=category)

    def refresh(self):
        if self.loading:
            return
        self.loading = True
        self.refresh_button.state(["disabled"])
        self.status.set("Reading system information...")
        self.root.update_idletasks()

        def worker():
            try:
                data = collect_hardware_info()
                error = None
            except Exception as exc:  # noqa: BLE001 - surface worker errors in the GUI
                data = None
                error = str(exc)
            self.root.after(0, lambda: self.finish_refresh(data, error))

        thread = threading.Thread(target=worker, daemon=True)
        thread.start()

    def finish_refresh(self, data, error):
        self.loading = False
        self.refresh_button.state(["!disabled"])

        if error:
            self.status.set("Refresh failed: {}".format(error))
            messagebox.showerror("Refresh failed", error, parent=self.root)
            return

        if data is None:
            self.status.set("Refresh failed: no data returned")
            return

        self.data = data
        current_title = (
            self.notebook.tab(self.notebook.select(), "text")
            if self.notebook.tabs()
            else ""
        )

        for tab_id in self.notebook.tabs():
            self.notebook.forget(tab_id)

        for category, values in data.items():
            frame = ttk.Frame(self.notebook, padding=8)
            frame.columnconfigure(0, weight=1)
            frame.rowconfigure(0, weight=1)

            tree = ttk.Treeview(
                frame, columns=("value",), show="tree headings", selectmode="browse"
            )
            tree.heading("#0", text="Item", anchor=tk.W)
            tree.heading("value", text="Value", anchor=tk.W)
            tree.column("#0", width=220, minwidth=140, stretch=False)
            tree.column("value", width=560, minwidth=200, stretch=True)

            y_scroll = ttk.Scrollbar(frame, orient=tk.VERTICAL, command=tree.yview)
            x_scroll = ttk.Scrollbar(frame, orient=tk.HORIZONTAL, command=tree.xview)
            tree.configure(yscrollcommand=y_scroll.set, xscrollcommand=x_scroll.set)
            tree.grid(row=0, column=0, sticky="nsew")
            y_scroll.grid(row=0, column=1, sticky="ns")
            x_scroll.grid(row=1, column=0, sticky="ew")
            for label, value in values.items():
                if "\n" in str(value):
                    parent = tree.insert("", tk.END, text=label, values=())
                    for line in str(value).splitlines():
                        tree.insert(parent, tk.END, text=line, values=())
                else:
                    tree.insert("", tk.END, text=label, values=(value,))
            self.notebook.add(frame, text=category)

        if current_title:
            titles = [
                self.notebook.tab(tab_id, "text")
                for tab_id in self.notebook.tabs()
            ]
            if current_title in titles:
                self.notebook.select(titles.index(current_title))

        self.status.set("Information refreshed")

    def copy_report(self):
        if not self.data:
            self.status.set("No hardware information available yet")
            return
        lines = []
        for category, values in self.data.items():
            lines.append("[{}]".format(category))
            for key, value in values.items():
                if "\n" in str(value):
                    lines.append("{}:".format(key))
                    lines.extend(
                        "  {}".format(line) for line in str(value).splitlines()
                    )
                else:
                    lines.append("{}: {}".format(key, value))
            lines.append("")
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append("\n".join(lines).rstrip())
            self.status.set("Report copied to clipboard")
        except tk.TclError as error:
            messagebox.showerror("Copy failed", str(error), parent=self.root)


def configure_tk_runtime():
    """Point Tcl/Tk at the base Python installation when running in a venv."""
    if sys.prefix == sys.base_prefix:
        return

    tcl_root = os.path.join(sys.base_prefix, "tcl")
    tcl_library = os.path.join(tcl_root, "tcl8.6")
    tk_library = os.path.join(tcl_root, "tk8.6")
    if not os.path.isdir(tcl_library) or not os.path.isdir(tk_library):
        return

    os.environ.setdefault("TCL_LIBRARY", tcl_library)
    os.environ.setdefault("TK_LIBRARY", tk_library)


def main():
    configure_tk_runtime()
    try:
        root = tk.Tk()
    except tk.TclError as error:
        print("Unable to start the KitInspect window: {}".format(error), file=sys.stderr)
        return 1
    HardwareInfoApp(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
