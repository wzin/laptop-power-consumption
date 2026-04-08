#!/usr/bin/env python3
"""
Real-time power consumption monitor for ThinkBook 16p G5 IRX.
Reads Intel RAPL energy counters and battery discharge rate.

Usage: python3 power_monitor.py
  (will prompt for sudo to make RAPL counters readable)

The "Total System" line requires running on battery (unplug AC).
It reads the battery discharge rate which covers ALL components
(CPU, dGPU, display, SSD, RAM, fans, WiFi, USB, etc.).
"""

import os
import subprocess
import time
import signal
import sys
from pathlib import Path
from collections import deque

import matplotlib
matplotlib.use('QtAgg')
import matplotlib.pyplot as plt
from matplotlib.animation import FuncAnimation

RAPL_PATHS = {
    "Package (CPU+iGPU)": "/sys/class/powercap/intel-rapl:0/energy_uj",
    "CPU Cores": "/sys/class/powercap/intel-rapl:0:0/energy_uj",
    "iGPU/Uncore": "/sys/class/powercap/intel-rapl:0:1/energy_uj",
}

BAT_POWER_NOW = "/sys/class/power_supply/BAT0/power_now"
BAT_STATUS = "/sys/class/power_supply/BAT0/status"
BAT_CAPACITY = "/sys/class/power_supply/BAT0/capacity"
BAT_ENERGY_NOW = "/sys/class/power_supply/BAT0/energy_now"

TOTAL_SYSTEM = "Total System (battery)"

HISTORY_SECONDS = 300  # 5 minutes of history
SAMPLE_INTERVAL_MS = 1000  # 1 second


def read_sysfs_int(path: str) -> int | None:
    try:
        return int(Path(path).read_text().strip())
    except (PermissionError, FileNotFoundError, ValueError):
        return None


def read_sysfs_str(path: str) -> str:
    try:
        return Path(path).read_text().strip()
    except Exception:
        return ""


def ensure_rapl_readable():
    """Make RAPL energy_uj files readable, using sudo if needed."""
    needs_chmod = []
    for path in RAPL_PATHS.values():
        p = Path(path)
        if p.exists() and not os.access(path, os.R_OK):
            needs_chmod.append(path)

    if needs_chmod:
        print("RAPL energy counters are not readable. Requesting sudo to fix permissions...")
        cmd = ["sudo", "chmod", "a+r"] + needs_chmod
        try:
            subprocess.run(cmd, check=True)
            print("Permissions updated successfully.")
        except subprocess.CalledProcessError:
            print("ERROR: Failed to make RAPL counters readable.")
            print("Try manually: sudo chmod a+r /sys/class/powercap/intel-rapl:*/energy_uj")
            sys.exit(1)


def get_battery_discharge_watts() -> float | None:
    """Read total system power from battery discharge rate.
    Returns watts if discharging, None if on AC or unavailable."""
    status = read_sysfs_str(BAT_STATUS)
    if status != "Discharging":
        return None
    power_uw = read_sysfs_int(BAT_POWER_NOW)
    if power_uw is not None and power_uw > 0:
        return power_uw / 1_000_000
    return None


def get_battery_info() -> str:
    status = read_sysfs_str(BAT_STATUS)
    capacity = read_sysfs_str(BAT_CAPACITY)
    energy_now = read_sysfs_int(BAT_ENERGY_NOW)
    parts = []
    if capacity:
        parts.append(f"BAT: {capacity}% ({status})")
    if energy_now is not None:
        parts.append(f"{energy_now / 1_000_000:.1f} Wh remaining")
    if status != "Discharging":
        parts.append("Unplug AC to see total system power")
    return "  |  ".join(parts)


def main():
    ensure_rapl_readable()

    # Detect available RAPL domains
    available = {}
    for name, path in RAPL_PATHS.items():
        val = read_sysfs_int(path)
        if val is not None:
            available[name] = path

    if not available:
        print("ERROR: No RAPL energy counters found on this system.")
        sys.exit(1)

    # All domains to plot (RAPL + total system from battery)
    all_domains = list(available.keys()) + [TOTAL_SYSTEM]

    print(f"Monitoring {len(available)} RAPL domains: {', '.join(available.keys())}")
    print(f"Total system power: available when on battery (unplug AC)")

    # State
    max_points = HISTORY_SECONDS * 1000 // SAMPLE_INTERVAL_MS
    timestamps = deque(maxlen=max_points)
    power_data = {name: deque(maxlen=max_points) for name in all_domains}
    prev_energy = {name: read_sysfs_int(path) for name, path in available.items()}
    prev_time = time.monotonic()
    start_time = time.monotonic()

    # Plot setup
    fig, (ax_main, ax_avg) = plt.subplots(
        2, 1, figsize=(12, 7), height_ratios=[3, 1],
        gridspec_kw={'hspace': 0.3}
    )
    fig.canvas.manager.set_window_title('ThinkBook 16p G5 - Power Monitor')

    colors = {
        "Package (CPU+iGPU)": "#e74c3c",
        "CPU Cores": "#3498db",
        "iGPU/Uncore": "#2ecc71",
        TOTAL_SYSTEM: "#9b59b6",
    }
    lines = {}
    for name in all_domains:
        style = dict(linewidth=1.5)
        if name == TOTAL_SYSTEM:
            style.update(linewidth=2.5, linestyle='--')
        line, = ax_main.plot([], [], label=name, color=colors[name], **style)
        lines[name] = line

    ax_main.set_ylabel('Power (W)')
    ax_main.set_xlabel('Time (seconds)')
    ax_main.set_title('Real-Time Power Consumption')
    ax_main.legend(loc='upper right', fontsize=9)
    ax_main.set_ylim(0, 50)
    ax_main.grid(True, alpha=0.3)

    # Average power bar chart
    bar_colors = [colors[n] for n in all_domains]
    bars = ax_avg.barh(all_domains, [0] * len(all_domains), color=bar_colors)
    ax_avg.set_xlabel('Average Power (W)')
    ax_avg.set_title('Session Average')
    ax_avg.set_xlim(0, 50)

    avg_texts = []
    for i in range(len(all_domains)):
        t = ax_avg.text(0.3, i, '', va='center', fontsize=9)
        avg_texts.append(t)

    bat_text = ax_main.text(
        0.01, 0.97, '', transform=ax_main.transAxes,
        fontsize=8, verticalalignment='top',
        bbox=dict(boxstyle='round', facecolor='wheat', alpha=0.5)
    )

    def update(frame):
        nonlocal prev_energy, prev_time

        now = time.monotonic()
        dt = now - prev_time
        if dt < 0.1:
            return lines.values()

        elapsed = now - start_time
        timestamps.append(elapsed)

        # Sample RAPL domains
        for name, path in available.items():
            energy = read_sysfs_int(path)
            if energy is not None and prev_energy[name] is not None:
                delta = energy - prev_energy[name]
                if delta < 0:  # counter overflow
                    delta += 2**32
                power_w = delta / (dt * 1_000_000)
                power_data[name].append(power_w)
            else:
                power_data[name].append(0)
            prev_energy[name] = energy

        # Sample total system power from battery
        bat_watts = get_battery_discharge_watts()
        power_data[TOTAL_SYSTEM].append(bat_watts if bat_watts is not None else float('nan'))

        prev_time = now

        # Update lines
        ts = list(timestamps)
        for name in all_domains:
            pd = list(power_data[name])
            lines[name].set_data(ts, pd)

        # Auto-scale time axis
        if ts:
            ax_main.set_xlim(max(0, ts[-1] - HISTORY_SECONDS), ts[-1] + 2)

        # Auto-scale power axis
        all_powers = [p for d in power_data.values() for p in d if p == p]  # skip NaN
        if all_powers:
            max_p = max(all_powers)
            ax_main.set_ylim(0, max(10, max_p * 1.2))

        # Update average bars and labels
        max_avg = 10
        for i, name in enumerate(all_domains):
            pd = [p for p in power_data[name] if p == p]  # skip NaN
            avg = sum(pd) / len(pd) if pd else 0
            bars[i].set_width(avg)
            avg_texts[i].set_position((avg + 0.3, i))
            if name == TOTAL_SYSTEM and not pd:
                avg_texts[i].set_text("on AC — unplug to measure")
            else:
                avg_texts[i].set_text(f"{avg:.1f} W")
            max_avg = max(max_avg, avg)
        ax_avg.set_xlim(0, max(10, max_avg * 1.3))

        bat_text.set_text(get_battery_info())

        return lines.values()

    ani = FuncAnimation(  # noqa: F841
        fig, update, interval=SAMPLE_INTERVAL_MS, blit=False, cache_frame_data=False
    )

    def on_close(event):
        sys.exit(0)

    fig.canvas.mpl_connect('close_event', on_close)
    signal.signal(signal.SIGINT, lambda *_: sys.exit(0))

    plt.tight_layout()
    plt.show()


if __name__ == "__main__":
    main()
