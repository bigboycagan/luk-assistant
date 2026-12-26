"""Readings, volume, time, and the short list of system commands LUK may run."""
import ctypes
import datetime
import functools
import re
import subprocess
import sys

import psutil

from app.tools.base import ToolError

NO_WINDOW = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0

# Every command LUK can run. The model can only pick a name from this list, never write a command.
# name: (arguments, spoken line, question to ask first)
COMMANDS: dict[str, tuple[list[str], str, str | None]] = {
    "lock": (["rundll32.exe", "user32.dll,LockWorkStation"], "Locking the computer.", None),
    "check internet": (["ping", "-n", "2", "-w", "1500", "1.1.1.1"], "Your internet connection is working.", None),
    "cancel shutdown": (["shutdown", "/a"], "The shutdown is cancelled.", None),
    "restart": (["shutdown", "/r", "/t", "15"], "Restarting in fifteen seconds. Say cancel shutdown to stop it.",
                "Shall I restart the computer? Unsaved work will be lost."),
    "shut down": (["shutdown", "/s", "/t", "15"], "Shutting down in fifteen seconds. Say cancel shutdown to stop it.",
                  "Shall I shut down the computer? Unsaved work will be lost."),
    "flush dns": (["ipconfig", "/flushdns"], "The DNS cache is cleared.",
                  "That changes the network configuration. Shall I clear the DNS cache?"),
}


def get_system_stats() -> str:
    memory, disk = psutil.virtual_memory(), psutil.disk_usage("C:\\" if sys.platform == "win32" else "/")
    line = (f"The processor is at {psutil.cpu_percent(0.3):.0f} percent. {memory.used / 2**30:.0f} of "
            f"{memory.total / 2**30:.0f} gigabytes of memory are in use, and the main drive has {disk.free / 2**30:.0f} gigabytes free.")
    battery = psutil.sensors_battery()
    return line + (f" The battery is at {battery.percent:.0f} percent." if battery else "")


class _Memory(ctypes.Structure):
    _fields_ = [("total", ctypes.c_ulonglong), ("free", ctypes.c_ulonglong), ("used", ctypes.c_ulonglong)]


class _Load(ctypes.Structure):
    _fields_ = [("gpu", ctypes.c_uint), ("memory", ctypes.c_uint)]


@functools.cache
def _nvml():
    """NVIDIA's own library, asked directly. Starting nvidia-smi for each reading would cost far more."""
    library, card = ctypes.WinDLL("nvml.dll"), ctypes.c_void_p()
    if library.nvmlInit_v2() or library.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(card)):
        raise OSError("no NVIDIA card")
    return library, card


def gpu_numbers() -> tuple[int, int, int, int]:
    """Temperature in degrees, load in percent, memory used and total in MB."""
    try:
        library, card = _nvml()
        temperature, load, memory = ctypes.c_uint(), _Load(), _Memory()
        failed = (library.nvmlDeviceGetTemperature(card, 0, ctypes.byref(temperature)) or library.nvmlDeviceGetUtilizationRates(card, ctypes.byref(load))
                  or library.nvmlDeviceGetMemoryInfo(card, ctypes.byref(memory)))
        if failed:
            raise OSError(f"NVML error {failed}")
    except (OSError, AttributeError) as error:
        raise ToolError("I can't read the graphics card.") from error
    return temperature.value, load.gpu, round(memory.used / 2**20), round(memory.total / 2**20)


def get_gpu_stats() -> str:
    temperature, load, used, total = gpu_numbers()
    return (f"The graphics card is at {temperature} degrees and {load} percent load, "
            f"with {used / 1024:.1f} of {total / 1024:.0f} gigabytes of memory in use.")


def get_running_processes() -> str:
    totals: dict[str, int] = {}
    count = 0
    for process in psutil.process_iter(["name", "memory_info"]):
        count += 1
        name, memory = process.info["name"], process.info["memory_info"]
        if name and memory:
            name = re.sub(r"\.exe$", "", name, flags=re.I)
            totals[name] = totals.get(name, 0) + memory.rss
    top = sorted(totals.items(), key=lambda item: -item[1])[:3]
    listed = ", ".join(f"{name} with {size / 2**30:.1f}" for name, size in top)
    return f"{count} processes are running. The largest are {listed} gigabytes."


def get_time() -> str:
    now = datetime.datetime.now()
    return f"It is {now:%H:%M} on {now:%A}, {now.day} {now:%B}."


def _endpoint():
    import comtypes
    from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume

    comtypes.CoInitialize()
    device = AudioUtilities.GetSpeakers()
    device = getattr(device, "_dev", device)
    return device.Activate(IAudioEndpointVolume._iid_, comtypes.CLSCTX_ALL, None).QueryInterface(IAudioEndpointVolume)


def change_volume(level: str) -> str:
    """level is 0 to 100, or one of up, down, mute, unmute."""
    volume, spoken = _endpoint(), level.strip().lower()
    if spoken in ("mute", "unmute"):
        volume.SetMute(spoken == "mute", None)
        return "Muted." if spoken == "mute" else "The sound is back on."
    now = round(volume.GetMasterVolumeLevelScalar() * 100)
    number = re.search(r"\d+", spoken)
    if spoken in ("up", "down"):
        target = now + (15 if spoken == "up" else -15)
    elif number:
        target = int(number.group())
    else:
        raise ToolError("Give me a volume between zero and one hundred.")
    target = max(0, min(100, target))
    volume.SetMasterVolumeLevelScalar(target / 100, None)
    if target:
        volume.SetMute(False, None)
    return f"Volume at {target} percent."


def is_silent() -> bool:
    """True if Windows would play LUK's voice at no volume."""
    volume = _endpoint()
    return bool(volume.GetMute()) or volume.GetMasterVolumeLevelScalar() < 0.01


def confirm_command(command: str) -> str | None:
    return COMMANDS[command][2] if command in COMMANDS else None


def run_approved_command(command: str) -> str:
    if command not in COMMANDS:
        raise ToolError("That command is not on my approved list.")
    arguments, line, _ = COMMANDS[command]
    try:
        done = subprocess.run(arguments, capture_output=True, timeout=15, creationflags=NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise ToolError(f"The command {command} failed.") from error
    if done.returncode:
        raise ToolError("There seems to be no internet connection." if command == "check internet" else f"The command {command} failed.")
    return line
