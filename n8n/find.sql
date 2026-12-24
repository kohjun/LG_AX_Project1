-- 사람에게 알릴 것을 찾는다. n8n이 10초마다 돌린다. 찾은 줄에는 보내 본 횟수를 하나 올려 둔다.
-- 알리는 것은 두 가지다: 요청의 상태 변화(request_changes)와 세탁기가 도는 중에 보낸 알림(notices).
-- 받는 곳이 받지 않으면 30초, 1분, 2분, 4분을 쉬며 모두 다섯 번까지만 보낸다. 전에는 30분 동안 10초마다 보냈다.
WITH changed AS (
    UPDATE request_changes c
       SET tries = c.tries + 1, tried_at = now()
      FROM requests r
     WHERE r.id = c.request
       AND c.told_at IS NULL
       -- 사람이 무언가 해야 하거나 알아야 하는 상태만 알린다. 접수, 설계됨, 검사 통과, 시험 통과는 지나가는 상태라 알리지 않는다
       AND c.status IN ('되묻는 중', '승인 대기', '못 만듦', '설치됨', '되돌림')
       AND r.ended = ''                               -- 고객이 넣지 않겠다고 했거나 그만둔 요청은 알리지 않는다
       -- 쓰는 모습을 보고 에이전트가 먼저 고쳐 보다가 만들지 못한 것은 알리지 않는다. 고객은 그런 일을 시킨 적이 없다
       AND NOT (r.source = '사용 기록' AND c.status = '못 만듦')
       AND c.at < now() - interval '2 seconds'        -- 화면이 상태를 적은 바로 뒤에 까닭과 제목을 채우므로 잠깐 기다린다
       AND c.at > now() - interval '30 minutes'       -- 오래 꺼져 있다가 켜졌을 때 지난 일을 한꺼번에 보내지 않는다
       -- 그 요청의 가장 새 상태만. 고객이 물음에 바로 대답하면 화면이 '접수'를 다시 적으므로 지나간 물음은 알리지 않는다
       AND c.id = (SELECT max(id) FROM request_changes WHERE request = c.request)
       AND c.tries < 5
       AND (c.tried_at IS NULL OR c.tried_at < now() - interval '30 seconds' * power(2, c.tries - 1))
 RETURNING c.id, c.status, r.text, r.title, r.why, r.source
), noticed AS (
    UPDATE notices n
       SET tries = n.tries + 1, tried_at = now()
     WHERE n.told_at IS NULL
       AND n.at > now() - interval '30 minutes'
       AND n.tries < 5
       AND (n.tried_at IS NULL OR n.tried_at < now() - interval '30 seconds' * power(2, n.tries - 1))
 RETURNING n.id, n.text, n.clock
)
-- id는 '어느 표:번호'다. 보낸 뒤에 알렸다고 적을 때 이 값으로 줄을 찾는다(bake.js). title 칸에는 알림이면 세탁기의 시계가 온다
-- source는 요청이 온 곳이다('고객의 말', '사용 기록'). 알릴 말이 이것에 따라 달라진다(say.js)
SELECT kind || ':' || number AS id, status, text, title, why, source
  FROM (
        SELECT 'change' AS kind, id AS number, status, text, title, why, source FROM changed
        UNION ALL
        SELECT 'notice', id, '알림', text, clock, '', '' FROM noticed
       ) found
 ORDER BY kind, number
