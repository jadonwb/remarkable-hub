"""Unit tests for Paper Pro uinput pad bridge."""

from __future__ import annotations

import pytest

from rm_hub.pad import (
    ABS_PRESSURE,
    ABS_TILT_X,
    ABS_TILT_Y,
    ABS_X,
    ABS_Y,
    BTN_TOUCH,
    EV_ABS,
    EV_KEY,
    INPUT_EVENT_STRUCT,
    PAPER_PRO_MAX_X,
    PAPER_PRO_MAX_Y,
    decode_events,
    geometry_for_orientation,
    pack_uinput_abs_setup,
    pack_uinput_setup,
    transform_event,
)


def test_geometry_orientations() -> None:
    p = geometry_for_orientation("portrait")
    assert (p.max_x, p.max_y) == (PAPER_PRO_MAX_X, PAPER_PRO_MAX_Y)
    l = geometry_for_orientation("landscape")
    assert (l.max_x, l.max_y) == (PAPER_PRO_MAX_Y, PAPER_PRO_MAX_X)
    with pytest.raises(ValueError):
        geometry_for_orientation("upside-down")


def test_transform_event_landscape_ccw() -> None:
    assert transform_event(EV_ABS, ABS_X, 1000, "landscape") == (EV_ABS, ABS_Y, PAPER_PRO_MAX_X - 1000)
    assert transform_event(EV_ABS, ABS_Y, 2500, "landscape") == (EV_ABS, ABS_X, 2500)
    assert transform_event(EV_ABS, ABS_PRESSURE, 2048, "landscape") == (EV_ABS, ABS_PRESSURE, 2048)
    assert transform_event(EV_ABS, ABS_TILT_X, 1200, "landscape") == (EV_ABS, ABS_TILT_Y, -1200)
    assert transform_event(EV_ABS, ABS_TILT_Y, -500, "landscape") == (EV_ABS, ABS_TILT_X, -500)
    assert transform_event(EV_KEY, BTN_TOUCH, 1, "landscape") == (EV_KEY, BTN_TOUCH, 1)


def test_transform_event_landscape_cw() -> None:
    assert transform_event(EV_ABS, ABS_X, 1000, "landscape-cw") == (EV_ABS, ABS_Y, 1000)
    assert transform_event(EV_ABS, ABS_Y, 2500, "landscape-cw") == (EV_ABS, ABS_X, PAPER_PRO_MAX_Y - 2500)


def test_decode_events_handles_split_chunks() -> None:
    raw = INPUT_EVENT_STRUCT.pack(10, 20, EV_ABS, ABS_X, 500) + INPUT_EVENT_STRUCT.pack(
        10, 21, EV_KEY, BTN_TOUCH, 1
    )
    chunks = [raw[:7], raw[7:30], raw[30:]]
    decoded = list(decode_events(chunks))
    assert decoded == [(10, 20, EV_ABS, ABS_X, 500), (10, 21, EV_KEY, BTN_TOUCH, 1)]


def test_uinput_struct_sizes() -> None:
    assert len(pack_uinput_abs_setup(ABS_X, 0, PAPER_PRO_MAX_X, 2832)) == 28
    assert len(pack_uinput_setup("reMarkable Paper Pro Pad")) == 92
