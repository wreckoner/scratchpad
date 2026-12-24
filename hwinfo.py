"""A small, standard-library-only hardware information viewer."""

import ctypes
import os
import platform
import re
import shutil
import subprocess
import sys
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

    if sys.platform == "darwin":
        name = mac_sysctl_value("machdep.cpu.brand_string") or name
        physical_count = mac_sysctl_value("hw.physicalcpu")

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
        except (ImportError, OSError):
            pass

    if not name:
        name = UNAVAILABLE

    return {
        "Processor": name,
        "Architecture": platform.machine() or UNAVAILABLE,
        "Logical processors": str(logical_count) if logical_count else UNAVAILABLE,
        "Physical cores": physical_count or UNAVAILABLE,
    }


def memory_details():
    total = available = 0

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
    elif sys.platform.startswith("linux"):
        values = {}
        for line in read_text("/proc/meminfo").splitlines():
            match = re.match(r"^(MemTotal|MemAvailable):\s+(\d+)\s+kB", line)
            if match:
                values[match.group(1)] = int(match.group(2)) * 1024
        total = values.get("MemTotal", 0)
        available = values.get("MemAvailable", 0)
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

    return {
        "Installed memory": format_bytes(total) if total else UNAVAILABLE,
        "Available memory": format_bytes(available) if available else UNAVAILABLE,
    }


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

    if not result:
        result["Hardware identification"] = UNAVAILABLE
    return result


def graphics_details():
    devices = []

    if os.name == "nt":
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

    return {
        "Graphics adapter {}".format(index + 1): device
        for index, device in enumerate(devices)
    } or {"Graphics adapter": UNAVAILABLE}


def storage_details():
    roots = []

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
    elif sys.platform == "darwin" and os.path.isdir("/Volumes"):
        try:
            roots = ["/"] + [
                os.path.join("/Volumes", name)
                for name in os.listdir("/Volumes")
            ]
        except OSError:
            roots = ["/"]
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
    return volumes or {"Storage": UNAVAILABLE}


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

    return temperatures or {"Temperature sensors": UNAVAILABLE}


def collect_hardware_info():
    return {
        "System": {**platform_details(), **firmware_details()},
        "Processor": cpu_details(),
        "Memory": memory_details(),
        "Graphics": graphics_details(),
        "Storage": storage_details(),
        "Sensors": sensor_details(),
    }


class HardwareInfoApp:
    def __init__(self, root):
        self.root = root
        self.root.title("HWInfo - Hardware Information")
        self.root.geometry("900x600")
        self.root.minsize(620, 420)

        header = ttk.Frame(root, padding=(12, 10))
        header.pack(fill=tk.X)
        ttk.Label(
            header, text="Hardware Information", font=("TkDefaultFont", 16, "bold")
        ).pack(side=tk.LEFT)
        ttk.Button(header, text="Copy report", command=self.copy_report).pack(
            side=tk.RIGHT, padx=(8, 0)
        )
        ttk.Button(header, text="Refresh", command=self.refresh).pack(side=tk.RIGHT)

        self.notebook = ttk.Notebook(root)
        self.notebook.pack(fill=tk.BOTH, expand=True, padx=12, pady=(0, 8))
        self.status = tk.StringVar(value="Ready")
        ttk.Label(root, textvariable=self.status, anchor=tk.W, padding=(12, 4)).pack(
            fill=tk.X
        )
        self.refresh()

    def refresh(self):
        self.status.set("Reading system information...")
        self.root.update_idletasks()
        self.data = collect_hardware_info()

        for tab_id in self.notebook.tabs():
            self.notebook.forget(tab_id)

        for category, values in self.data.items():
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
                tree.insert("", tk.END, text=label, values=(value,))
            self.notebook.add(frame, text=category)

        self.status.set("Information refreshed")

    def copy_report(self):
        lines = []
        for category, values in self.data.items():
            lines.append("[{}]".format(category))
            lines.extend("{}: {}".format(key, value) for key, value in values.items())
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
        print("Unable to start the HWInfo window: {}".format(error), file=sys.stderr)
        return 1
    HardwareInfoApp(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
