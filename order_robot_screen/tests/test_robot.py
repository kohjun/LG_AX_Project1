"""가상 로봇. 부른 차례, 이동, 도착."""

import pytest

from core.robot import IDLE, MOVING, SERVING, Robot, RobotError


class Clock:
    def __init__(self):
        self.now = 100.0

    def __call__(self) -> float:
        return self.now

    def go(self, seconds: float) -> None:
        self.now += seconds


@pytest.fixture
def clock():
    return Clock()


def test_a_resting_robot_leaves_for_the_first_caller_and_arrives_after_the_travel_time(clock):
    robot, arrived = Robot(travel=4.0, clock=clock), []
    robot.on_arrived(arrived.append)
    assert robot.state() == {"status": IDLE, "table": None, "queue": [], "eta": 0.0, "served": 0}
    assert robot.tick() is None
    assert robot.call(3) == 1 and robot.call(1) == 2 and robot.call(3) == 1  # 두 번 불러도 차례는 하나
    assert robot.tick() == "left" and (robot.status, robot.table, robot.queue) == (MOVING, 3, [1])
    clock.go(3.9)
    assert robot.tick() is None and robot.eta() == pytest.approx(0.1) and arrived == []
    clock.go(0.2)
    assert robot.tick() == "arrived" and robot.status == SERVING and arrived == [3] and robot.eta() == 0.0
    assert robot.tick() is None  # 일을 마칠 때까지 그 자리에 있는다


def test_it_takes_the_callers_in_order(clock):
    robot, arrived = Robot(travel=1.0, clock=clock), []
    robot.on_arrived(arrived.append)
    for table in (2, 5, 4):
        robot.call(table)
    for _ in range(3):
        robot.tick()
        clock.go(1.0)
        robot.tick()
        robot.done()
    assert arrived == [2, 5, 4] and robot.served == 3 and robot.status == IDLE and robot.queue == []


def test_calling_from_the_table_it_is_at_or_heading_to_does_not_queue_again(clock):
    robot = Robot(clock=clock)
    robot.call(2)
    robot.tick()
    assert robot.call(2) == 0 and robot.queue == []
    clock.go(10)
    robot.tick()
    assert robot.call(2) == 0 and robot.queue == []


def test_it_cannot_leave_while_moving_or_serving_nor_finish_when_not_serving(clock):
    robot = Robot(clock=clock)
    with pytest.raises(RobotError):
        robot.done()
    robot.go_to(1)
    with pytest.raises(RobotError):
        robot.go_to(2)
    with pytest.raises(RobotError):
        robot.done()
    clock.go(10)
    robot.tick()
    with pytest.raises(RobotError):
        robot.go_to(2)
    robot.done()
    robot.go_to(2)  # 차례에 없던 테이블로도 보낼 수 있다
    assert robot.table == 2
