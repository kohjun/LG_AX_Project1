"""밤에는 약하게, 아침에 마저 탈수. 사람이 직접 쓴 첫 기능이다."""


def feature(washer):
    washer.wash(60, 40)
    washer.rinse(2)
    if 7 <= washer.hour() < 22:
        washer.spin(1200, 8)
        return
    washer.spin(400, 5)
    washer.wait_until(7)
    if washer.door_opened():
        washer.notify("문이 열려 아침 탈수는 하지 않았어요")
        return
    washer.spin(1200, 8)
    washer.notify("탈수까지 끝났어요")
