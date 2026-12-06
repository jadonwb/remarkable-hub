"""Stream reMarkable Paper Pro stylus events over SSH into a Linux uinput graphics tablet."""

from __future__ import annotations

import fcntl
import os
import signal
import struct
import subprocess
import sys
from dataclasses import dataclass
from typing import Iterable, Iterator

# Linux input event constants (include/uapi/linux/input-event-codes.h)
EV_SYN = 0x00
EV_KEY = 0x01
EV_ABS = 0x03

SYN_REPORT = 0

BTN_TOOL_PEN = 320
BTN_TOOL_RUBBER = 321
BTN_TOUCH = 330
BTN_STYLUS = 331
BTN_STYLUS2 = 332

ABS_X = 0
ABS_Y = 1
ABS_PRESSURE = 24
ABS_DISTANCE = 25
ABS_TILT_X = 26
ABS_TILT_Y = 27

INPUT_PROP_POINTER = 0x00

# Modern Linux uinput ioctl numbers (x86_64 / aarch64)
UI_DEV_CREATE = 0x5501
UI_DEV_DESTROY = 0x5502
UI_DEV_SETUP = 0x405C5503
UI_ABS_SETUP = 0x401C5504
UI_SET_EVBIT = 0x40045564
UI_SET_KEYBIT = 0x40045565
UI_SET_ABSBIT = 0x40045567
UI_SET_PROPBIT = 0x4004556E

BUS_VIRTUAL = 0x06

# Paper Pro ("Elan marker input", /dev/input/event2) hardware axis limits
PAPER_PRO_MAX_X = 11180
PAPER_PRO_MAX_Y = 15340
PAPER_PRO_RES_X = 2832
PAPER_PRO_RES_Y = 2064
PAPER_PRO_MAX_PRESSURE = 4096
PAPER_PRO_MAX_DISTANCE = 65535
PAPER_PRO_TILT_MIN = -9000
PAPER_PRO_TILT_MAX = 9000

# 64-bit Linux struct input_event: timeval (16 bytes) + type (u16) + code (u16) + value (s32)
INPUT_EVENT_STRUCT = struct.Struct("<qqHHi")

PEN_KEYS = (BTN_TOOL_PEN, BTN_TOOL_RUBBER, BTN_TOUCH, BTN_STYLUS, BTN_STYLUS2)


@dataclass(frozen=True)
class PadGeometry:
    max_x: int
    max_y: int
    res_x: int
    res_y: int


def geometry_for_orientation(orientation: str) -> PadGeometry:
    if orientation == "portrait":
        return PadGeometry(PAPER_PRO_MAX_X, PAPER_PRO_MAX_Y, PAPER_PRO_RES_X, PAPER_PRO_RES_Y)
    if orientation in ("landscape", "landscape-cw"):
        return PadGeometry(PAPER_PRO_MAX_Y, PAPER_PRO_MAX_X, PAPER_PRO_RES_Y, PAPER_PRO_RES_X)
    raise ValueError(f"Unsupported orientation: {orientation}")


def transform_event(
    ev_type: int,
    code: int,
    value: int,
    orientation: str = "landscape",
) -> tuple[int, int, int]:
    """Remap Paper Pro stylus axis coordinates for the chosen tablet orientation."""
    if ev_type != EV_ABS:
        return ev_type, code, value

    if orientation == "portrait":
        return ev_type, code, value

    if orientation == "landscape":
        if code == ABS_X:
            return EV_ABS, ABS_Y, max(0, min(PAPER_PRO_MAX_X, PAPER_PRO_MAX_X - value))
        if code == ABS_Y:
            return EV_ABS, ABS_X, max(0, min(PAPER_PRO_MAX_Y, value))
        if code == ABS_TILT_X:
            return EV_ABS, ABS_TILT_Y, -value
        if code == ABS_TILT_Y:
            return EV_ABS, ABS_TILT_X, value
        return ev_type, code, value

    if orientation == "landscape-cw":
        if code == ABS_X:
            return EV_ABS, ABS_Y, max(0, min(PAPER_PRO_MAX_X, value))
        if code == ABS_Y:
            return EV_ABS, ABS_X, max(0, min(PAPER_PRO_MAX_Y, PAPER_PRO_MAX_Y - value))
        if code == ABS_TILT_X:
            return EV_ABS, ABS_TILT_Y, value
        if code == ABS_TILT_Y:
            return EV_ABS, ABS_TILT_X, -value
        return ev_type, code, value

    raise ValueError(f"Unsupported orientation: {orientation}")


def decode_events(stream: Iterable[bytes]) -> Iterator[tuple[int, int, int, int, int]]:
    """Decode raw 64-bit Linux input_event chunks into (sec, usec, type, code, value)."""
    buf = bytearray()
    size = INPUT_EVENT_STRUCT.size
    for chunk in stream:
        if not chunk:
            break
        buf.extend(chunk)
        offset = 0
        limit = len(buf) - (len(buf) % size)
        while offset < limit:
            yield INPUT_EVENT_STRUCT.unpack_from(buf, offset)
            offset += size
        if offset:
            del buf[:offset]


def pack_uinput_abs_setup(
    code: int,
    minimum: int,
    maximum: int,
    resolution: int = 0,
) -> bytes:
    # struct uinput_abs_setup { __u16 code; __u16 pad; struct input_absinfo absinfo; }
    # struct input_absinfo { __s32 value, minimum, maximum, fuzz, flat, resolution; }
    return struct.pack("<HHiiiiii", code, 0, 0, minimum, maximum, 0, 0, resolution)


def pack_uinput_setup(name: str, vendor: int = 0x256C, product: int = 0x006E) -> bytes:
    # struct uinput_setup { struct input_id id (4x u16); char name[80]; __u32 ff_effects_max; }
    encoded = name.encode("utf-8")[:79]
    return struct.pack("<HHHH80sI", BUS_VIRTUAL, vendor, product, 1, encoded.ljust(80, b"\x00"), 0)


class UInputTablet:
    """Virtual Linux graphics tablet backed by /dev/uinput."""

    def __init__(self, orientation: str = "landscape", name: str = "reMarkable Paper Pro Pad") -> None:
        self.orientation = orientation
        self.name = name
        self.geometry = geometry_for_orientation(orientation)
        self._fd: int | None = None

    def open(self) -> None:
        fd = os.open("/dev/uinput", os.O_WRONLY | os.O_NONBLOCK)
        try:
            fcntl.ioctl(fd, UI_SET_EVBIT, EV_SYN)
            fcntl.ioctl(fd, UI_SET_EVBIT, EV_KEY)
            fcntl.ioctl(fd, UI_SET_EVBIT, EV_ABS)
            fcntl.ioctl(fd, UI_SET_PROPBIT, INPUT_PROP_POINTER)

            for key in PEN_KEYS:
                fcntl.ioctl(fd, UI_SET_KEYBIT, key)

            axes = (
                (ABS_X, 0, self.geometry.max_x, self.geometry.res_x),
                (ABS_Y, 0, self.geometry.max_y, self.geometry.res_y),
                (ABS_PRESSURE, 0, PAPER_PRO_MAX_PRESSURE, 0),
                (ABS_DISTANCE, 0, PAPER_PRO_MAX_DISTANCE, 0),
                (ABS_TILT_X, PAPER_PRO_TILT_MIN, PAPER_PRO_TILT_MAX, 0),
                (ABS_TILT_Y, PAPER_PRO_TILT_MIN, PAPER_PRO_TILT_MAX, 0),
            )
            for code, lo, hi, res in axes:
                fcntl.ioctl(fd, UI_SET_ABSBIT, code)
                fcntl.ioctl(fd, UI_ABS_SETUP, pack_uinput_abs_setup(code, lo, hi, res))

            fcntl.ioctl(fd, UI_DEV_SETUP, pack_uinput_setup(self.name))
            fcntl.ioctl(fd, UI_DEV_CREATE)
            self._fd = fd
        except Exception:
            os.close(fd)
            raise

    def emit(self, ev_type: int, code: int, value: int) -> None:
        if self._fd is None:
            return
        os.write(self._fd, INPUT_EVENT_STRUCT.pack(0, 0, ev_type, code, value))

    def release_all(self) -> None:
        if self._fd is None:
            return
        for key in PEN_KEYS:
            self.emit(EV_KEY, key, 0)
        self.emit(EV_ABS, ABS_PRESSURE, 0)
        self.emit(EV_SYN, SYN_REPORT, 0)

    def close(self) -> None:
        if self._fd is None:
            return
        try:
            self.release_all()
            fcntl.ioctl(self._fd, UI_DEV_DESTROY)
        except OSError:
            pass
        finally:
            os.close(self._fd)
            self._fd = None


def run_pad_bridge(
    rm_host: str = "root@remarkable",
    device: str = "/dev/input/event2",
    orientation: str = "landscape",
    verbose: bool = False,
) -> int:
    """Stream Paper Pro stylus events over SSH into a virtual uinput graphics tablet."""
    tablet = UInputTablet(orientation=orientation)
    try:
        tablet.open()
    except OSError as exc:
        print(f"Failed to open /dev/uinput: {exc}", file=sys.stderr)
        print("Ensure your user has read/write permission on /dev/uinput.", file=sys.stderr)
        return 1

    ssh_cmd = [
        "ssh",
        "-o",
        "BatchMode=yes",
        "-o",
        "ConnectTimeout=8",
        "-o",
        "TCPKeepAlive=yes",
        "-o",
        "ServerAliveInterval=10",
        rm_host,
        f"cat {device}",
    ]
    proc = subprocess.Popen(
        ssh_cmd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        bufsize=0,
    )

    stopping = False

    def _handle_signal(_signum: int, _frame: object) -> None:
        nonlocal stopping
        stopping = True
        if proc.poll() is None:
            proc.terminate()

    prev_int = signal.signal(signal.SIGINT, _handle_signal)
    prev_term = signal.signal(signal.SIGTERM, _handle_signal)

    print(
        f"Paper Pro pad active ({orientation}, {tablet.geometry.max_x}x{tablet.geometry.max_y}) "
        f"streaming {rm_host}:{device} -> /dev/uinput. Press Ctrl+C to stop.",
        flush=True,
    )

    try:
        assert proc.stdout is not None

        def _chunks() -> Iterator[bytes]:
            while not stopping:
                chunk = proc.stdout.read(INPUT_EVENT_STRUCT.size * 16)
                if not chunk:
                    break
                yield chunk

        for _sec, _usec, ev_type, code, value in decode_events(_chunks()):
            if stopping:
                break
            out_type, out_code, out_val = transform_event(ev_type, code, value, orientation)
            tablet.emit(out_type, out_code, out_val)
            if verbose and out_type != EV_SYN:
                print(f"ev type={out_type} code={out_code} val={out_val}", flush=True)
    finally:
        signal.signal(signal.SIGINT, prev_int)
        signal.signal(signal.SIGTERM, prev_term)
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
        stderr_msg = proc.stderr.read().decode("utf-8", errors="replace").strip() if proc.stderr else ""
        tablet.close()
        if stderr_msg and not stopping:
            print(stderr_msg, file=sys.stderr)

    return 0 if stopping or proc.returncode == 0 else (proc.returncode or 1)
