-- 요청과 그 상태. 상태의 원본은 여기 한 곳이다(계획서 3절의 규칙 3).
-- 여러 번 돌려도 같은 결과가 되게 썼다. 새 데이터베이스에는 Docker가 처음 켤 때 넣고, 화면도 처음 이을 때 한 번 돌린다.

-- 요청 하나에 한 줄. 지금 상태가 적힌다.
CREATE TABLE IF NOT EXISTS requests (
    id         uuid PRIMARY KEY,
    source     text NOT NULL,             -- 어디서 온 요청인가. '고객의 말', 또는 쓰는 모습을 보고 에이전트가 먼저 꺼낸 '사용 기록'
    text       text NOT NULL,             -- 고객이 처음 한 말
    lane       text NOT NULL DEFAULT '',  -- AI가 고른 갈래: 만들기, 되묻기, 못 만듦
    status     text NOT NULL CHECK (status IN ('접수', '되묻는 중', '설계됨', '검사 통과', '시험 통과', '승인 대기', '설치됨', '되돌림', '못 만듦')),
    ended      text NOT NULL DEFAULT '',  -- 설치까지 가지 않고 끝났으면 그 까닭(넣지 않음, 그만둠 …). 상태 이름은 그대로 둔다
    title      text NOT NULL DEFAULT '',  -- 만든 기능의 제목
    why        text NOT NULL DEFAULT '',  -- 못 만든 까닭. 고객에게 한 말 그대로
    feature    text NOT NULL DEFAULT '',  -- 꾸러미 이름
    version    integer,                   -- 꾸러미 버전
    created_at timestamptz NOT NULL DEFAULT now(),
    changed_at timestamptz NOT NULL DEFAULT now()
);

-- 상태를 적을 때마다 한 줄. 지우거나 고치지 않는다. n8n은 이 표에서 아직 알리지 않은 줄을 찾는다.
CREATE TABLE IF NOT EXISTS request_changes (
    id      bigserial PRIMARY KEY,
    request uuid NOT NULL REFERENCES requests (id),
    status  text NOT NULL,
    at      timestamptz NOT NULL DEFAULT now(),
    told_at timestamptz,                  -- n8n이 사람에게 알린 때. 알리지 않았으면 비어 있다
    tries   integer NOT NULL DEFAULT 0,   -- n8n이 보내 본 횟수. 받는 곳이 받지 않으면 다섯 번까지만 보낸다(n8n/find.sql)
    tried_at timestamptz                  -- 마지막으로 보내 본 때
);

ALTER TABLE request_changes ADD COLUMN IF NOT EXISTS tries integer NOT NULL DEFAULT 0;  -- 먼저 만들어진 데이터베이스에도 넣는다
ALTER TABLE request_changes ADD COLUMN IF NOT EXISTS tried_at timestamptz;

CREATE INDEX IF NOT EXISTS request_changes_untold ON request_changes (id) WHERE told_at IS NULL;

-- 누가 상태를 적든(화면, 나중의 에이전트와 직원용 서버) 변화가 빠지지 않게 데이터베이스가 직접 남긴다.
-- 같은 상태를 다시 적어도 한 줄이 생긴다. 두 번째로 되물은 것도 알려야 하기 때문이다.
CREATE OR REPLACE FUNCTION note_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    INSERT INTO request_changes (request, status) VALUES (NEW.id, NEW.status);
    RETURN NEW;
END $$;

DROP TRIGGER IF EXISTS requests_changed ON requests;
CREATE TRIGGER requests_changed AFTER INSERT OR UPDATE OF status ON requests
    FOR EACH ROW EXECUTE FUNCTION note_change();

-- 아래 네 표는 요청 하나가 지나온 것을 남긴다. 덧붙이기만 하고 고치지 않는다(계획서 3절의 데이터 모델).

-- 설계서. AI가 고객의 말을 어떻게 알아들었나. 되물을 때마다 다시 쓰므로 요청 하나에 여러 줄이 생긴다.
CREATE TABLE IF NOT EXISTS specs (
    id      bigserial PRIMARY KEY,
    request uuid NOT NULL REFERENCES requests (id),
    round   integer NOT NULL,              -- 고객의 대답을 몇 번 들은 뒤에 쓴 설계서인가. 처음은 0
    lane    text NOT NULL,                 -- 만들기, 되묻기, 못 만듦
    title   text NOT NULL DEFAULT '',
    said    jsonb NOT NULL DEFAULT '[]',   -- 고객이 말한 값
    assumed jsonb NOT NULL DEFAULT '[]',   -- 고객이 말하지 않아 AI가 정한 값
    asks    jsonb NOT NULL DEFAULT '[]',   -- 되물은 것
    why     text NOT NULL DEFAULT '',      -- 못 만든다고 한 까닭
    scenes  jsonb NOT NULL DEFAULT '[]',   -- 이 설계서대로 만들면 통과해야 하는 장면
    at      timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS specs_request ON specs (request);

-- 장면별 시험 결과. 코드를 한 번 쓸 때마다(attempt) 장면 하나에 한 줄.
CREATE TABLE IF NOT EXISTS test_runs (
    id      bigserial PRIMARY KEY,
    request uuid NOT NULL REFERENCES requests (id),
    attempt integer NOT NULL,              -- 몇 번째로 쓴 코드인가. 처음은 1
    scene   text NOT NULL,                 -- 장면의 제목. 검사기가 막아 장면을 돌리지 못했으면 빈 글
    passed  boolean NOT NULL,
    log     jsonb NOT NULL DEFAULT '{}',   -- 틀린 것(problems)과 세탁기가 한 일의 시간표(timetable)
    at      timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS test_runs_request ON test_runs (request);

-- 기능 코드의 버전. 시험을 통과해 꾸러미로 저장한 것만 적힌다. 서명(signature)은 BUILD 02에서 더한다.
CREATE TABLE IF NOT EXISTS features (
    id         bigserial PRIMARY KEY,
    request    uuid NOT NULL REFERENCES requests (id),
    feature    text NOT NULL,              -- 꾸러미 이름
    version    integer NOT NULL,
    title      text NOT NULL,
    appliances text[] NOT NULL DEFAULT '{washer}',
    code       text NOT NULL,
    scenes     jsonb NOT NULL DEFAULT '[]', -- 이 코드가 통과한 장면
    at         timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE features ADD COLUMN IF NOT EXISTS improves integer;  -- 이 버전이 고친 앞 버전. 고객이 새로 시켜 만든 것이면 비어 있다

CREATE INDEX IF NOT EXISTS features_name ON features (feature, version);

-- 쓴 코드. 코드를 한 번 쓸 때마다 한 줄이고, 검사나 시험에서 떨어진 것도 남는다. 통과해 꾸러미가 된 코드는 features에도 적힌다.
CREATE TABLE IF NOT EXISTS attempts (
    id       bigserial PRIMARY KEY,
    request  uuid NOT NULL REFERENCES requests (id),
    attempt  integer NOT NULL,             -- 몇 번째로 쓴 코드인가. test_runs의 attempt와 같은 수
    code     text NOT NULL,
    passed   boolean NOT NULL,
    problems jsonb NOT NULL DEFAULT '[]',  -- 검사기나 시험이 틀렸다고 한 것
    at       timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS attempts_request ON attempts (request);

-- 세탁기가 도는 중에 휴대폰으로 보낸 알림("표준 코스가 끝났어요"). n8n이 요청의 상태와 같은 길로 사람에게 알린다.
CREATE TABLE IF NOT EXISTS notices (
    id       bigserial PRIMARY KEY,
    text     text NOT NULL,
    clock    text NOT NULL DEFAULT '',     -- 그때 가상 세탁기의 시계(07:10). 진짜 시각은 at
    at       timestamptz NOT NULL DEFAULT now(),
    told_at  timestamptz,
    tries    integer NOT NULL DEFAULT 0,
    tried_at timestamptz
);

CREATE INDEX IF NOT EXISTS notices_untold ON notices (id) WHERE told_at IS NULL;

-- 가전과 지금 켜진 기능 묶음. 묶음이 바뀔 때마다 setup_version이 하나씩 는다.
-- 고객이 본 번호와 지금 번호가 같을 때만 바꾸는 일을 UPDATE 한 문장으로 해서(store/installs.py의 SWAP),
-- 두 사람이 같은 순간에 넣어도 한 사람만 들어간다.
CREATE TABLE IF NOT EXISTS appliances (
    id            text PRIMARY KEY,                  -- 가전 하나. 이 프로젝트의 세탁기는 'washer'
    kind          text NOT NULL DEFAULT 'washer',
    setup_version integer NOT NULL DEFAULT 0 CHECK (setup_version >= 0),
    active_setup  jsonb NOT NULL DEFAULT '[]',       -- 지금 켜진 기능들(이름, 버전, 제목, 고객의 말, 파일의 지문)
    changed_at    timestamptz NOT NULL DEFAULT now()
);

-- 누가 언제 켜고 되돌렸나. 묶음이 바뀔 때마다 한 줄이고, 그때의 묶음을 통째로 적어 둔다(되돌리면 그 모습으로 간다).
-- 줄은 고치거나 지우지 않는다. 되돌리기도 새 줄이다.
CREATE TABLE IF NOT EXISTS installs (
    appliance     text NOT NULL REFERENCES appliances (id),
    setup_version integer NOT NULL CHECK (setup_version >= 0),   -- 이 일로 된 묶음의 번호
    action        text GENERATED ALWAYS AS (split_part(why, ':', 1)) STORED,  -- 처음, 설치, 고침, 되돌림
    why           text NOT NULL,                     -- 예: '설치: 밤에는 살살 탈수', '되돌림: 설치: 밤에는 살살 탈수'
    features      jsonb NOT NULL DEFAULT '[]',       -- 이 일 뒤의 묶음
    before        integer CHECK (before >= 0 AND before < setup_version),  -- 되돌리면 이 번호의 모습이 된다
    approved_by   text NOT NULL DEFAULT '',          -- 승낙한 사람. 이름을 모르면 빈 글
    at            timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (appliance, setup_version)
);

-- 세탁기를 쓴 기록. 기능이 돈 결과와 고객이 한 일이다. 덧붙이기만 하고 고치지 않는다.
-- 고칠 때가 됐다는 신호를 찾는 규칙(watch/signals.py)이 이 표를 읽는다. 시각은 세탁기의 달력과 시계로 적는다.
CREATE TABLE IF NOT EXISTS usage_events (
    id        bigserial PRIMARY KEY,
    appliance text NOT NULL,                 -- 어느 가전인가. appliances.id와 같은 이름
    kind      text NOT NULL CHECK (kind IN ('켬', '돌림', '문 엶', '값 바꿈', '되돌림')),
    feature   text NOT NULL DEFAULT '',      -- 꾸러미 이름. 기본 코스로 돌렸으면 빈 글
    version   integer NOT NULL DEFAULT 0,
    happened  timestamp NOT NULL,            -- 세탁기의 달력과 시계로 언제
    run       timestamp,                     -- 어느 번에 일어난 일인가(그 번을 시작한 때). 켬과 되돌림에는 없다
    detail    jsonb NOT NULL DEFAULT '{}',   -- 돌림: 걸린 시간과 끝난 상태. 문 엶: 잠겨 있었나. 값 바꿈: 무엇을 얼마로
    at        timestamptz NOT NULL DEFAULT now()  -- 진짜 시계로 적은 때
);

CREATE INDEX IF NOT EXISTS usage_events_appliance ON usage_events (appliance, id);

-- 쓰는 모습을 보고 고객에게 꺼낸 제안. 한 번에 하나만 기다리고, 거절한 것은 30일 동안 다시 꺼내지 않으려고 닫힌 것도 남긴다(watch/suggest.py).
-- 시각은 세탁기의 달력으로 적는다.
CREATE TABLE IF NOT EXISTS suggestions (
    id          bigserial PRIMARY KEY,
    appliance   text NOT NULL,
    key         text NOT NULL,                -- 신호의 이름. 같은 기능의 같은 버전에서 같은 일이면 같다
    kind        text NOT NULL CHECK (kind IN ('시각이 어긋남', '손으로 바꿈', '되돌림')),
    feature     text NOT NULL,
    version     integer NOT NULL,             -- 고치려는 버전
    new_version integer,                      -- 만들어 둔 고친 버전
    state       text NOT NULL DEFAULT '기다림' CHECK (state IN ('기다림', '켬', '거절', '못 만듦', '되돌림')),
    words       text NOT NULL DEFAULT '',     -- 고객에게 한 말
    ask         jsonb NOT NULL DEFAULT '{}',  -- 어떻게 고치자는 것인가
    seen        jsonb NOT NULL DEFAULT '[]',  -- 근거가 된 때
    raised      timestamp NOT NULL,           -- 꺼낸 때
    closed      timestamp,                    -- 고객이 답했거나 만들지 못한 때
    at          timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE suggestions ADD COLUMN IF NOT EXISTS request uuid REFERENCES requests (id);  -- 고친 버전을 만든 요청. 화면이 답을 받으면 이 요청의 상태를 바꾼다

CREATE INDEX IF NOT EXISTS suggestions_appliance ON suggestions (appliance, id);
-- 고객의 답을 기다리는 제안은 가전마다 하나뿐이다. 두 프로그램이 같은 때에 꺼내려 해도 하나만 적힌다
CREATE UNIQUE INDEX IF NOT EXISTS suggestions_one_waiting ON suggestions (appliance) WHERE state = '기다림';

-- 쓴 기록을 살펴보라는 부름. n8n이 가전마다 하루에 한 줄을 넣고(n8n/ask.sql), 일꾼(uv run -m maker.daily --wait)이 가져가 살펴본 뒤 결과를 적는다.
-- n8n은 부르기만 하고 Python을 모른다. 일꾼은 이 표만 보고 n8n을 모른다. 일꾼이 꺼져 있던 날의 부름은 켜질 때까지 기다린다.
CREATE TABLE IF NOT EXISTS looks (
    id         bigserial PRIMARY KEY,
    appliance  text NOT NULL,                  -- 어느 가전인가. appliances.id와 같은 이름
    asked_by   text NOT NULL DEFAULT 'n8n',    -- 누가 불렀나
    asked_at   timestamptz NOT NULL DEFAULT now(),
    started_at timestamptz,                    -- 일꾼이 가져간 때
    ended_at   timestamptz,                    -- 살펴보기를 마친 때
    outcome    text NOT NULL DEFAULT '' CHECK (outcome IN ('', '제안함', '까닭을 물음', '못 만듦', '꺼낼 것 없음', '실패')),
    note       text NOT NULL DEFAULT ''        -- 무엇을 제안했는지, 왜 실패했는지
);

CREATE INDEX IF NOT EXISTS looks_appliance ON looks (appliance, id);
-- 아직 가져가지 않은 부름은 가전마다 하나뿐이다. 일꾼이 며칠 꺼져 있어도 부름이 쌓이지 않는다
CREATE UNIQUE INDEX IF NOT EXISTS looks_one_asked ON looks (appliance) WHERE started_at IS NULL;
