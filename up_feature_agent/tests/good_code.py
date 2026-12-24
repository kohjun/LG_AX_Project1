"""막으면 안 되는 코드. 앞의 여덟 개는 AI가 실제로 쓴 것이다."""

GOOD = {
    "밤 탈수 (AI)": """
def feature(a):
    a.rinse(2)
    h = a.hour()
    if h >= 22 or h < 7:
        a.spin(400, 5)
        a.wait_until(7)
    a.spin(1200, 8)
    a.notify("세탁이 끝났습니다.")
""",
    "양이 많으면 헹굼 추가 (AI)": """
def feature(a):
    heavy = a.load_kg() > 6
    a.wash(30, 40)
    if heavy:
        a.rinse(3)
    else:
        a.rinse(2)
    a.spin(1000, 7)
""",
    "꺼낼 때까지 뒤집기 (AI)": """
def feature(a):
    a.spin(1200, 8)
    a.notify("탈수가 끝났습니다.")
    for i in range(3):
        a.wait_minutes(30)
        if a.door_opened():
            break
        a.tumble(3)
""",
    "여섯 시간 동안 뒤집기 (AI)": """
def feature(a):
    a.wash(60, 60)
    a.rinse(3)
    a.spin(1200, 10)
    for i in range(12):
        a.wait_minutes(30)
        if a.door_opened():
            return
        a.tumble(3)
    a.notify('빨래가 아직 안에 있어요. 꺼내 주세요.')
""",
    "주말에만 소리 (AI)": """
def feature(a):
    w = a.weekday()
    if w == "토" or w == "일":
        a.set_sound(True)
    else:
        a.set_sound(False)
    a.rinse(1)
    a.spin(800, 6)
""",
    "주말에만 소리, 짧게 (AI)": """
def feature(a):
    a.set_sound(a.weekday() in ('토', '일'))
    a.rinse(1)
    a.spin(800, 6)
""",
    "세 시간 방치하면 다시 헹굼 (AI)": """
def feature(a):
    a.spin(1200, 8)
    a.wait_minutes(180)
    if not a.door_opened():
        a.rinse(1)
        a.spin(800, 5)
""",
    "세 시간 방치하면 다시 헹굼 2 (AI)": """
def feature(a):
    a.spin(1200, 8)
    a.wait_minutes(180)
    if a.door_opened():
        return
    a.rinse(1)
    a.spin(800, 5)
""",
    "양에 따라 시간 계산": '''
"""양에 따라 시간 계산"""

def feature(washer):
    """1kg마다 5분씩 더 빤다."""
    minutes = 20 + washer.load_kg() * 5
    if minutes > 60:
        minutes = 60
    washer.wash(minutes=minutes, temp=40)
    washer.spin(rpm=1000, minutes=7)
    washer.notify(f"{minutes}분 동안 빨았어요")
''',
    "회전수를 차례로 올리기": """
def feature(washer):
    for rpm in (400, 800, 1200):
        washer.spin(rpm, 3)
    left = (7 - washer.hour()) % 24
    message = "아침이에요" if left == 0 else "끝났어요"
    washer.notify(message)
    washer.notify(f"{washer.hour():02d}시")
""",
    "세어 가며 기다리기": """
def feature(washer):
    count = 0
    for hour in range(24):
        if washer.hour() == 7 and washer.weekday() not in "토일":
            break
        washer.wait_minutes(60)
        count += 1
    washer.notify(f"{count}시간 기다렸어요")
    washer.spin(1200 if count else 800, 8)
""",
}
