"""LG 공식 SDK가 가상 세탁기를 읽을 수 있는지 시험한다. 인터넷을 쓰지 않는다."""

import asyncio

import pytest
from thinqconnect import WasherDevice

from bridge.thinq import DEVICE_ID, PROFILE, VirtualThinQApi
from core.washer import Scene, Washer
from features.night_spin import feature

LG = PROFILE["property"][0]
LG_STATES = set(LG["runState"]["currentState"]["value"]["r"])


def read_with_lg_sdk(washer, minute):
    async def read():
        api = VirtualThinQApi(washer, minute)
        (found,) = await api.async_get_device_list()
        info = found["deviceInfo"]
        device = WasherDevice(
            thinq_api=api,
            device_id=found["deviceId"],
            device_type=info["deviceType"],
            model_name=info["modelName"],
            alias=info["alias"],
            reportable=info["reportable"],
            profile=await api.async_get_device_profile(DEVICE_ID),
        )
        device.set_status(await api.async_get_device_status(DEVICE_ID))
        main = device.get_sub_device("main")
        return main.get_status("current_state"), main.remain_time

    return asyncio.run(read())


@pytest.mark.parametrize(
    "minute, state, left",
    [(0, "RUNNING", (9, 8)), (70, "RINSING", (7, 58)), (85, "SPINNING", (7, 43)), (300, "RESERVED", (4, 8)), (548, "END", (0, 0))],
)
def test_lg_sdk_reads_the_virtual_washer(minute, state, left):
    washer = Washer(Scene(hour=22)).run(feature)
    assert read_with_lg_sdk(washer, minute) == (state, {"hour": left[0], "minute": left[1]})


def test_every_state_name_exists_in_lg_format():
    scenes = [Scene(hour=22), *(Scene(hour=22, events=((90, e),)) for e in ("leak", "stop_button"))]
    seen = {"INITIAL"}
    for scene in scenes:
        washer = Washer(scene).run(feature)
        seen |= {washer.state, *(step.state for step in washer.steps)}
    assert seen <= LG_STATES


def test_timer_fits_lg_range():
    washer = Washer(Scene()).run(lambda w: [w.wait_minutes(900) for _ in range(2)])
    timer = washer.status(0)["timer"]
    assert timer["totalHour"] == 30
    for name, value in timer.items():
        allowed = LG["timer"][name]["value"]["r"]
        assert allowed["min"] <= value <= allowed["max"]


def test_control_is_not_open_yet():
    api = VirtualThinQApi(Washer())
    with pytest.raises(NotImplementedError):
        asyncio.run(api.async_post_device_control(DEVICE_ID, {}))
