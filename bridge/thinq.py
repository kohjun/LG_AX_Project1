"""LG 공식 SDK(thinqconnect)가 가상 세탁기를 진짜 기기처럼 읽게 해 준다.

인터넷에 연결하지 않는다. SDK가 LG 서버에 보내는 요청을 여기서 받아 가상 세탁기의 상태로 답한다.
지금은 읽기만 된다. 조작은 승인 절차를 만드는 BUILD 02에서 붙인다.
"""

import json
from pathlib import Path

from thinqconnect import ThinQApi

from core.washer import Washer

DEVICE_ID = "virtual-washer-1"
PROFILE = json.loads(Path(__file__).with_name("lg_washer_profile.json").read_text(encoding="utf-8"))


class VirtualThinQApi(ThinQApi):
    def __init__(self, washer: Washer, minute: int = 0) -> None:
        super().__init__(session=None, access_token="virtual", country_code="KR", client_id="virtual")
        self.washer = washer
        self.minute = minute  # 시작 후 몇 분의 모습을 보여 줄지

    async def async_request(self, method: str, endpoint: str, **kwargs):
        if endpoint == "devices":
            info = {"deviceType": "DEVICE_WASHER", "modelName": "VIRTUAL", "alias": "가상 세탁기", "reportable": True}
            return [{"deviceId": DEVICE_ID, "deviceInfo": info}]
        if endpoint == f"devices/{DEVICE_ID}/profile":
            return PROFILE
        if endpoint == f"devices/{DEVICE_ID}/state":
            return [self.washer.status(self.minute)]
        raise NotImplementedError(f"가상 세탁기가 아직 받지 않는 요청: {method} {endpoint}")
