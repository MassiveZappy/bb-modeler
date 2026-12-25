"""Collect a read-only Linux deployment report using the standard library."""

import argparse
import json
import os
import platform
import re
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from xml.etree import ElementTree


def run(command, *, env=None):
    return subprocess.check_output(
        command, env=env, stderr=subprocess.PIPE, text=True, timeout=15
    )


def failure(error):
    if isinstance(error, subprocess.CalledProcessError):
        message = (error.stderr or "").strip().splitlines()
        return (
            message[-1] if message else f"Process exited with status {error.returncode}"
        )
    return str(error)


def probe_cuda():
    try:
        info = ElementTree.fromstring(run(["nvidia-smi", "-q", "-x"]))
        driver = {
            "driver_version": info.findtext("driver_version"),
            "supported_cuda_version": info.findtext("cuda_version"),
            "gpus": [
                {
                    "name": gpu.findtext("product_name"),
                    "framebuffer_memory": {
                        field: gpu.findtext(f"fb_memory_usage/{field}")
                        for field in ("total", "used", "reserved", "free")
                    },
                }
                for gpu in info.findall("gpu")
            ],
        }
    except (OSError, subprocess.SubprocessError, ElementTree.ParseError) as error:
        driver = {"error": failure(error)}

    try:
        output = run(["nvcc", "--version"])
        match = re.search(r"release ([\d.]+)", output)
        toolkit = (
            {"version": match[1]} if match else {"error": "Unknown nvcc version format"}
        )
    except FileNotFoundError:
        toolkit = {"status": "nvcc not on PATH"}
    except (OSError, subprocess.SubprocessError) as error:
        toolkit = {"error": failure(error)}
    return {"nvidia_driver": driver, "toolkit": toolkit}


def probe_egl(backend):
    env = os.environ.copy()
    for name in ("DISPLAY", "WAYLAND_DISPLAY", "LIBGL_ALWAYS_SOFTWARE"):
        env.pop(name, None)
    if backend == "surfaceless":
        # Mesa's software flag alone does not prevent GLVND selecting NVIDIA.
        manifests = sorted(Path("/usr/share/glvnd/egl_vendor.d").glob("*_mesa.json"))
        if not manifests:
            return {"error": "Mesa EGL vendor manifest not found"}
        env["__EGL_VENDOR_LIBRARY_FILENAMES"] = os.pathsep.join(map(str, manifests))
        env["LIBGL_ALWAYS_SOFTWARE"] = "1"
    helper = Path(__file__).with_name("probe_egl.py")
    try:
        return json.loads(run([sys.executable, str(helper), backend], env=env))
    except (OSError, subprocess.SubprocessError, ValueError) as error:
        return {"error": failure(error)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--disk-path", type=Path, default=Path("."))
    args = parser.parse_args()
    if sys.platform != "linux":
        parser.error("Run the resource probe on Linux.")
    try:
        disk = shutil.disk_usage(args.disk_path)
        os_name = platform.freedesktop_os_release().get("PRETTY_NAME")
    except OSError as error:
        parser.exit(1, f"{error}\n")
    report = {
        "captured_at_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "os": os_name,
        "kernel": platform.release(),
        "architecture": platform.machine(),
        "python": platform.python_version(),
        "disk": {
            "path": str(args.disk_path),
            "total_bytes": disk.total,
            "used_bytes": disk.used,
            "available_bytes": disk.free,
        },
        "cuda": probe_cuda(),
        "headless_egl": {
            "devices": probe_egl("device"),
            "mesa_software_surfaceless": probe_egl("surfaceless"),
        },
    }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
