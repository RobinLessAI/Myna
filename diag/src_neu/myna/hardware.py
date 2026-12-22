"""Erkennt die Hardware und schlägt ein passendes Leistungsprofil vor."""
from __future__ import annotations

import os
import platform
from dataclasses import dataclass

import psutil


@dataclass
class HardwareInfo:
    ram_gb: float
    cpu_cores: int
    system: str          # "Windows", "Darwin", "Linux"
    machine: str         # "x86_64", "AMD64", "arm64"
    apple_silicon: bool

    @property
    def system_label(self) -> str:
        if self.system == "Darwin":
            return "Mac (Apple-Chip)" if self.apple_silicon else "Mac (Intel)"
        return {"Windows": "Windows", "Linux": "Linux"}.get(self.system, self.system)

    def summary(self) -> str:
        return (f"{self.system_label}, {self.ram_gb:.0f} GB Arbeitsspeicher, "
                f"{self.cpu_cores} Prozessorkerne")


def detect() -> HardwareInfo:
    system = platform.system()
    machine = platform.machine()
    cores = psutil.cpu_count(logical=False) or os.cpu_count() or 4
    return HardwareInfo(
        ram_gb=psutil.virtual_memory().total / (1024 ** 3),
        cpu_cores=int(cores),
        system=system,
        machine=machine,
        apple_silicon=(system == "Darwin" and machine == "arm64"),
    )


def recommend_profile(hw: HardwareInfo) -> str:
    """Wählt 'kompakt', 'standard' oder 'stark'."""
    # Werte leicht unter den Nennwerten, weil das System etwas Speicher reserviert.
    if hw.ram_gb >= 23:
        return "stark"
    if hw.ram_gb >= 11:
        return "standard"
    return "kompakt"


def worker_threads(hw: HardwareInfo | None = None) -> int:
    hw = hw or detect()
    return max(1, hw.cpu_cores)
