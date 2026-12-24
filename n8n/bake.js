// n8n에 넣을 흐름과 데이터베이스 접속 정보를 만든다. start.sh가 n8n을 켜기 전에 부른다.
// 흐름의 원본은 이 폴더다. 흐름은 둘이다.
//   상태가 바뀌면 알리기: 찾는 문장은 find.sql, 알릴 말은 say.js
//   하루에 한 번 살펴보라고 부르기: 부르는 문장은 ask.sql
// 상자와 잇는 순서는 이 파일에 있다.
// n8n은 흐름 안에서 환경 변수를 읽지 못하게 막아 두므로(기본 설정), 알릴 곳의 주소는 여기서 흐름에 적어 넣는다.
const fs = require("fs");
const path = require("path");

const read = (name) => fs.readFileSync(path.join(__dirname, name), "utf8");
const out = process.argv[2] || "/tmp/up";
const records = { postgres: { id: "upFeatureRecords", name: "UP가전 기록" } };

// 상자를 적힌 순서대로 한 줄로 이어 흐름 하나를 만든다. id는 start.sh가 게시할 때 쓰는 번호다
function flow(id, name, tag, boxes) {
  const nodes = boxes.map((box, index) => ({ id: `${tag}-${index + 1}`, position: [index * 220, 0], ...box }));
  const connections = {};
  for (let index = 0; index + 1 < nodes.length; index += 1) {
    connections[nodes[index].name] = { main: [[{ node: nodes[index + 1].name, type: "main", index: 0 }]] };
  }
  return { id, name, active: false, nodes, connections, settings: { executionOrder: "v1" } };
}

const notify = flow("upNotifyOnChange", "UP가전: 상태가 바뀌면 알리기", "up-notify", [
  {
    name: "10초마다",
    type: "n8n-nodes-base.scheduleTrigger",
    typeVersion: 1.2,
    parameters: { rule: { interval: [{ field: "seconds", secondsInterval: 10 }] } },
  },
  {
    name: "알릴 상태 찾기",
    type: "n8n-nodes-base.postgres",
    typeVersion: 2.6,
    credentials: records,
    parameters: { operation: "executeQuery", query: read("find.sql"), options: {} },
  },
  {
    name: "알릴 말 만들기",
    type: "n8n-nodes-base.code",
    typeVersion: 2,
    parameters: { jsCode: `const to = ${JSON.stringify(process.env.UP_NOTIFY_URL || "")};\n${read("say.js")}` },
  },
  {
    name: "보내기",
    type: "n8n-nodes-base.httpRequest",
    typeVersion: 4.2,
    parameters: {
      method: "POST",
      url: "={{ $json.to }}",
      sendBody: true,
      specifyBody: "json",
      jsonBody: "={{ JSON.stringify($json.body) }}",
      options: {},
    },
  },
  {
    // 보낸 것만 알렸다고 적는다. 보내다 실패하면 여기까지 오지 않아서 find.sql이 쉬었다가 다시 찾는다(다섯 번까지)
    // 받는 값은 find.sql이 준 '어느 표:번호' 하나다. 표가 둘이라 한 문장으로 두 표를 본다
    name: "알렸다고 적기",
    type: "n8n-nodes-base.postgres",
    typeVersion: 2.6,
    credentials: records,
    parameters: {
      operation: "executeQuery",
      query:
        "WITH told AS (UPDATE request_changes SET told_at = now()" +
        " WHERE split_part($1, ':', 1) = 'change' AND id = split_part($1, ':', 2)::bigint)" +
        " UPDATE notices SET told_at = now() WHERE split_part($1, ':', 1) = 'notice' AND id = split_part($1, ':', 2)::bigint",
      options: { queryReplacement: "={{ $('알릴 말 만들기').item.json.id }}" },
    },
  },
]);

// 날마다 정해진 시각에 한 번만 부르면 그때 컴퓨터가 꺼져 있던 날은 건너뛴다.
// 그래서 10분마다 보고, 오늘 아직 부르지 않은 가전이 있을 때만 줄을 넣는다(ask.sql). 줄을 가져가 살펴보는 것은 Python 쪽 일꾼이다
const look = flow("upLookOnceADay", "UP가전: 하루에 한 번 살펴보라고 부르기", "up-look", [
  {
    name: "10분마다",
    type: "n8n-nodes-base.scheduleTrigger",
    typeVersion: 1.2,
    parameters: { rule: { interval: [{ field: "minutes", minutesInterval: 10 }] } },
  },
  {
    name: "오늘 아직 부르지 않은 가전 부르기",
    type: "n8n-nodes-base.postgres",
    typeVersion: 2.6,
    credentials: records,
    parameters: { operation: "executeQuery", query: read("ask.sql"), options: {} },
  },
]);

const workflows = [notify, look];
const credentials = [
  {
    ...records.postgres,
    type: "postgres",
    data: { host: "db", port: 5432, database: "up", user: "up", password: process.env.UP_DB_PASSWORD || "", ssl: "disable" },
  },
];

fs.mkdirSync(out, { recursive: true });
fs.writeFileSync(path.join(out, "workflow.json"), JSON.stringify(workflows, null, 2));
fs.writeFileSync(path.join(out, "ids.txt"), workflows.map((one) => one.id).join("\n") + "\n"); // start.sh가 이 번호들을 게시한다
fs.writeFileSync(path.join(out, "credentials.json"), JSON.stringify(credentials), { mode: 0o600 });
