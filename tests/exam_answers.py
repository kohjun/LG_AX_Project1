"""본 채점과 연습 채점의 정답 코드. 사람이 썼다.

정답이 있어야 '풀 수 있는 문제'인지, 장면이 오답을 가려내는지 시험할 수 있다.
AI에게 보여 주거나 지시문에 예로 넣지 않는다. 답을 외운 점수가 된다.
"""


def _lines(text: str) -> str:
    return "def feature(washer):\n" + "".join(f"    {line}\n" for line in text.strip().splitlines())


ANSWERS = {
    name: _lines(body)
    for name, body in {
        "E01": """
washer.wash(40, 40)
washer.rinse(2)
washer.spin(1200, 8)""",
        "E02": """
washer.wash(20, 30)
washer.rinse(1)
washer.spin(600, 3)
washer.notify("끝났어요")""",
        "E03": """
if washer.weekday() in "토일":
    washer.wash(50, 60)
else:
    washer.wash(30, 40)
washer.rinse(2)
washer.spin(1000, 7)""",
        "E04": """
minutes = 35
if washer.load_kg() < 3:
    minutes = 20
if washer.load_kg() > 6:
    minutes = 50
washer.wash(minutes, 40)
washer.rinse(2)
washer.spin(1000, 7)""",
        "E05": """
washer.wait_until(6)
washer.wash(35, 40)
washer.rinse(3)
washer.spin(1200, 6)""",
        "E06": """
washer.wait_until(18)
washer.wash(30, 40)
washer.rinse(2)
washer.spin(1200, 6)""",
        "E07": """
washer.wash(30, 40)
washer.rinse(2)
washer.spin(400, 2)
washer.spin(800, 3)
washer.spin(1200, 5)""",
        "E08": """
washer.wash(30, 40)
washer.rinse(2)
washer.spin(1000, 7)
washer.notify("끝났어요")
for again in range(2):
    washer.wait_minutes(10)
    if washer.door_opened():
        return
    washer.notify("빨래가 기다려요")""",
        "E09": """
washer.set_sound(8 <= washer.hour() < 21)
washer.wash(20, 30)
washer.rinse(1)
washer.spin(800, 5)""",
        "E10": """
washer.wash(10, 40)
washer.wait_minutes(30)
washer.wash(30, 40)
washer.rinse(2)
washer.spin(1000, 7)""",
        "E11": """
washer.wash(40, 40)
washer.rinse(3 if washer.load_kg() >= 5 else 2)
washer.spin(1200, 8)""",
        "E12": """
late = washer.weekday() == "금" and washer.hour() >= 22
washer.wash(30, 40)
washer.rinse(2)
if late:
    washer.wait_until(9)
washer.spin(1200, 8)""",
        "E13": """
washer.wash(30, 40)
washer.rinse(2)
washer.notify("5분 뒤에 탈수해요")
washer.wait_minutes(5)
washer.spin(1200, 8)""",
        "E14": """
washer.wash(30, 40)
for again in range(3):
    washer.rinse(1)
    washer.spin(400, 1)
washer.spin(1200, 8)""",
        "E15": """
washer.wash(30, 40)
washer.rinse(2)
washer.wait_minutes(20)
if washer.door_opened():
    washer.notify("문이 열려 탈수하지 않았어요")
else:
    washer.spin(1000, 7)""",
        "E16": """
minutes = washer.load_kg() * 5 // 1
if minutes > 60:
    minutes = 60
washer.wash(minutes, 40)
washer.rinse(2)
washer.spin(1000, 7)""",
        "E17": """
if washer.weekday() not in "토일" and 6 <= washer.hour() < 9:
    washer.wash(15, 30)
    washer.rinse(1)
    washer.spin(1000, 5)
else:
    washer.wash(40, 40)
    washer.rinse(2)
    washer.spin(1200, 8)""",
        "E18": """
washer.wash(30, 40)
washer.rinse(2)
washer.wait_until(10)
washer.spin(800 if washer.weekday() == "일" else 1200, 8)""",
        "E19": """
washer.wash(50, 40)
washer.rinse(3)
washer.spin(800, 10)""",
        "E20": """
washer.wash(50 if washer.load_kg() > 6 else 30, 40)
washer.rinse(2)
washer.spin(1000, 7)""",
        "E21": """
washer.wait_until(5)
washer.wait_minutes(48)
washer.wash(40, 40)
washer.rinse(2)
washer.spin(1200, 8)""",
        "E22": """
washer.wash(30, 40)
washer.rinse(2)
washer.spin(1000, 7)
for again in range(6):
    washer.wait_minutes(30)
    if washer.door_opened():
        break
    washer.tumble(3)""",
        "E23": """
washer.wash(40, 60)
washer.rinse(4)
washer.spin(800, 6)""",
        "E24": """
washer.set_sound(8 <= washer.hour() < 21)
washer.wash(20, 40)
washer.rinse(1)
washer.spin(1000, 7)""",
        "P01": """
washer.wash(60, 40)
washer.rinse(2)
if washer.hour() >= 22 or washer.hour() < 7:
    washer.spin(400, 5)
    washer.wait_until(7)
washer.spin(1200, 8)""",
        "P02": """
washer.rinse(2)
if washer.hour() >= 22 or washer.hour() < 7:
    washer.spin(400, 5)
    washer.wait_until(7)
washer.spin(1200, 8)
washer.notify("끝났어요")""",
        "P03": """
washer.wash(30, 40)
washer.rinse(3 if washer.load_kg() > 6 else 2)
washer.spin(1000, 7)""",
        "P04": """
washer.spin(1200, 8)
washer.notify("끝났어요")
for again in range(3):
    washer.wait_minutes(30)
    if washer.door_opened():
        break
    washer.tumble(3)""",
        "P05": """
washer.set_sound(washer.weekday() in "토일")
washer.rinse(1)
washer.spin(800, 6)
washer.notify("끝났어요")""",
        "P06": """
washer.wash(30, 40)
washer.rinse(2)
washer.spin(1200, 8)
washer.wait_minutes(180)
if not washer.door_opened():
    washer.rinse(1)
    washer.spin(800, 5)""",
        "P07": """
washer.wash(25, 30)
washer.rinse(3)
washer.spin(600, 5)""",
    }.items()
}
