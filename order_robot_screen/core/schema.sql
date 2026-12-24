-- 주문 로봇 화면 에이전트의 표(PostgreSQL).
-- 여러 번 돌려도 되도록 모두 "없으면 만든다"로 적는다.

-- 메뉴판 ------------------------------------------------------------

create table if not exists meta (
    key    text primary key,
    value  text not null
);

create table if not exists categories (
    id       text primary key,
    name_ko  text not null,
    name_en  text not null,
    sort     integer not null
);

create table if not exists spicy_labels (
    level    smallint primary key check (level between 0 and 3),
    name_ko  text not null,
    name_en  text not null
);

-- 알레르기 이름의 목록. 메뉴와 선택 사항은 여기 있는 이름만 쓸 수 있다.
create table if not exists allergens (
    name     text primary key,
    name_en  text not null,
    sort     integer not null
);

create table if not exists tags (
    name  text primary key,
    sort  integer not null
);

create table if not exists option_groups (
    id              text primary key,
    name_ko         text not null,
    name_en         text not null,
    kind            text not null check (kind in ('one', 'many')),
    default_choice  text,
    sort            integer not null
);

create table if not exists option_choices (
    group_id  text not null references option_groups on delete cascade,
    id        text not null,
    name_ko   text not null,
    name_en   text not null,
    extra     integer not null default 0 check (extra >= 0),
    sort      integer not null,
    primary key (group_id, id)
);

create table if not exists choice_allergens (
    group_id   text not null,
    choice_id  text not null,
    allergen   text not null references allergens,
    primary key (group_id, choice_id, allergen),
    foreign key (group_id, choice_id) references option_choices on delete cascade
);

create table if not exists menu_items (
    id        text primary key,
    name_ko   text not null,
    name_en   text not null,
    category  text not null references categories,
    price     integer not null check (price >= 0),
    spicy     smallint not null default 0 check (spicy between 0 and 3),
    desc_ko   text not null default '',
    desc_en   text not null default '',
    sold_out  boolean not null default false
);

create table if not exists menu_allergens (
    menu_id   text not null references menu_items on delete cascade,
    allergen  text not null references allergens,
    primary key (menu_id, allergen)
);

create table if not exists menu_tags (
    menu_id  text not null references menu_items on delete cascade,
    tag      text not null references tags,
    sort     integer not null,
    primary key (menu_id, tag)
);

create table if not exists menu_options (
    menu_id   text not null references menu_items on delete cascade,
    group_id  text not null references option_groups,
    sort      integer not null,
    primary key (menu_id, group_id)
);

-- 주문과 결제 ---------------------------------------------------------
-- 손님이 누구인지는 적지 않는다. 이름도, 카드 번호도 받는 칸이 없다.

create table if not exists orders (
    id          bigint generated always as identity primary key,
    table_no    integer not null,
    status      text not null check (status in ('주문 중', '결제 중', '결제 끝', '취소')),
    total       integer not null check (total >= 0),
    created_at  timestamptz not null default now(),
    updated_at  timestamptz not null default now()
);

-- 메뉴판이 나중에 바뀌어도 기록은 그대로 남도록, 그때의 이름과 값을 함께 적는다.
create table if not exists order_lines (
    order_id     bigint not null references orders on delete cascade,
    line_id      integer not null,
    menu_id      text not null,
    name_ko      text not null,
    qty          integer not null check (qty > 0),
    unit_price   integer not null check (unit_price >= 0),
    options      jsonb not null default '{}',
    option_text  text[] not null default '{}',
    primary key (order_id, line_id)
);

-- 결제를 시도한 기록. 거절과 시간 초과도 남긴다.
create table if not exists payments (
    order_id     bigint not null references orders on delete cascade,
    seq          integer not null,
    share        integer not null check (share >= 0),
    amount       integer not null check (amount > 0),
    method       text not null,
    status       text not null check (status in ('승인', '거절', '시간 초과')),
    approval_no  text,
    at           timestamptz not null default now(),
    primary key (order_id, seq)
);

-- 화면 기록 -----------------------------------------------------------
-- 손님에게 보여 주려던 화면 설계서와 검사 결과. 화면 설계서는 다음 순서에서 만든다.

create table if not exists screen_log (
    id        bigint generated always as identity primary key,
    at        timestamptz not null default now(),
    table_no  integer not null,
    order_id  bigint references orders on delete set null,
    spec      jsonb not null,
    passed    boolean not null,
    fails     jsonb not null default '[]'
);

-- 채점 점수 ------------------------------------------------------------
-- 채점을 돌릴 때마다 한 줄. 무엇으로 답했는지(화면 제작 없음, 모범 답안, AI 이름)와 관문, 문제별 결과를 남긴다.
create table if not exists score_log (
    id       bigint generated always as identity primary key,
    at       timestamptz not null default now(),
    set_name text not null,                 -- exam, practice
    maker    text not null,
    total    integer not null check (total >= 0),
    done     integer not null check (done between 0 and total),
    passed   boolean,                       -- 관문을 모두 넘었는가. 관문이 없는 묶음이면 비움
    gates    jsonb not null,
    rows     jsonb not null
);

-- 알림함. 직원 호출, 결제 결과, 메뉴가 바뀐 뒤의 화면 검사 결과가 들어온다. n8n이 넣거나(via = 'n8n') 프로그램이 바로 넣는다.
-- 손님의 말과 결제 수단의 번호는 넣지 않는다.
create table if not exists alert_log (
    id        bigint generated always as identity primary key,
    at        timestamptz not null default now(),
    kind      text not null,
    table_no  integer,
    text      text not null default '',
    facts     jsonb not null default '{}',
    via       text not null default 'direct'
);
