-- 가전마다 하루에 한 번, 쓴 기록을 살펴보라고 부른다. n8n이 10분마다 돌리지만 줄은 가전마다 하루에 하나만 생긴다.
-- 정해진 시각에 한 번만 부르면 그때 컴퓨터가 꺼져 있던 날은 건너뛴다. 그래서 자주 보고, 오늘 아직 부르지 않은 가전만 부른다.
-- 앞의 부름을 아직 아무도 가져가지 않았으면 새로 넣지 않는다(looks_one_asked). 일꾼이 켜지면 그 한 줄을 가져간다.
-- 하루는 한국 날짜로 센다. 데이터베이스의 시간대에 맡기면 날이 아침 9시에 바뀐다. 자정이 지나 부르면 밤사이 만들어 둔 제안이 아침에 휴대폰에 떠 있다.
-- 부르기만 한다. 살펴보는 것은 일꾼(uv run -m maker.daily --wait)이고, n8n은 그것이 무엇으로 만들어졌는지 모른다.
INSERT INTO looks (appliance, asked_by)
SELECT a.id, 'n8n'
  FROM appliances a
 WHERE NOT EXISTS (
        SELECT 1 FROM looks l
         WHERE l.appliance = a.id
           AND (l.asked_at AT TIME ZONE 'Asia/Seoul')::date = (now() AT TIME ZONE 'Asia/Seoul')::date
       )
ON CONFLICT DO NOTHING
RETURNING id, appliance
