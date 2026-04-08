# Laptop Power Consumption Monitor

Real-time power consumption monitor for Linux laptops with Intel CPUs. Reads Intel RAPL energy counters and battery discharge rate, displaying live graphs of CPU package, core, iGPU, and total system power draw.

![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)
![Linux](https://img.shields.io/badge/platform-Linux-lightgrey)

## Features

- Real-time plotting of CPU package, core, and iGPU power consumption via Intel RAPL
- Total system power measurement from battery discharge rate (when on battery)
- Rolling 5-minute history graph
- Session average power bar chart
- Battery status overlay (capacity, charge state, remaining energy)
- Auto-scales axes to fit current readings

## Requirements

- Linux with Intel RAPL support (most Intel CPUs since Sandy Bridge)
- Python 3.10+
- A graphical environment (uses Qt for the plot window)

## Setup

```bash
git clone git@github.com:wzin/laptop-power-consumption.git
cd laptop-power-consumption

python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Usage

```bash
source .venv/bin/activate
python3 power_monitor.py
```

On first run (or after reboot), the script will prompt for `sudo` to make RAPL energy counters readable. You can also do this manually:

```bash
sudo chmod a+r /sys/class/powercap/intel-rapl:*/energy_uj
```

To make RAPL permissions persist across reboots, create a udev rule:

```bash
echo 'SUBSYSTEM=="powercap", ATTR{name}=="*", RUN+="/bin/chmod a+r /sys/class/powercap/%k/energy_uj"' | sudo tee /etc/udev/rules.d/99-rapl-read.rules
```

**To see total system power**, unplug AC power. The "Total System (battery)" line reads the battery discharge rate, which covers all components (CPU, dGPU, display, SSD, RAM, fans, WiFi, USB, etc.).

## What it shows

| Metric | Source | What it covers |
|---|---|---|
| **Package (CPU+iGPU)** | RAPL | Total CPU package power (cores + uncore + iGPU) |
| **CPU Cores** | RAPL | CPU cores only |
| **iGPU/Uncore** | RAPL | Integrated GPU and uncore subsystem |
| **Total System (battery)** | Battery discharge rate | Everything - CPU, GPU, display, storage, RAM, fans, peripherals |

Note: RAPL does not measure display, dGPU, NVMe, RAM, or USB power. For full system power draw, use the battery discharge measurement.

## Portable power station sizing

If you're working off-grid and need to size a portable power station, here's a rough guide based on a high-performance laptop (e.g., ThinkBook 16p G5 IRX with 300W PSU):

| Scenario | Avg draw | 6h energy | + 15% inverter loss | Recommended capacity |
|---|---|---|---|---|
| Light (browsing, editing) | ~40W | 240 Wh | 276 Wh | 300 Wh |
| Mixed (coding + occasional builds) | ~80W | 480 Wh | 552 Wh | 600 Wh |
| Heavy (compiling, Docker, CI) | ~120W | 720 Wh | 828 Wh | 1000 Wh |

Run `power_monitor.py` during a typical workload to get your actual average before purchasing.

## License

MIT
