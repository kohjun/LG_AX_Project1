// n8n에 넣을 흐름과 데이터베이스 접속 정보를 만든다. start.sh가 n8n을 켜기 전에 부른다.
// 흐름의 원본은 이 파일이다. n8n 화면에서 고친 것은 다음에 켤 때 이 파일의 것으로 돌아간다.
//
//   알림 받기(webhook) → 알림함에 넣기 → 메뉴가 바뀐 것만 → 기본 화면 검사(파이썬 창구) → 검사 결과 넣기
//
// 다른 곳(메신저 등)으로도 알리고 싶으면 "알림함에 넣기" 뒤에 상자를 더한다.
const fs = require("fs");

const out = process.argv[2] || "/tmp/robot";
const WORKFLOW = "orderRobotAlerts"; // start.sh가 이 번호로 게시한다
const records = { postgres: { id: "orderRobotRecords", name: "주문 로봇 기록" } };
const hook = process.env.ROBOT_CHECK_URL || "http://host.docker.internal:8765/check";
const put = "insert into alert_log (kind, table_no, text, facts, via) values ($1, $2, $3, $4::jsonb, 'n8n')";

const boxes = [
  {
    name: "알림 받기",
    type: "n8n-nodes-base.webhook",
    typeVersion: 2,
    webhookId: "order-robot",
    parameters: { httpMethod: "POST", path: "order-robot", responseMode: "onReceived", options: {} },
  },
  {
    name: "알림함에 넣기",
    type: "n8n-nodes-base.postgres",
    typeVersion: 2.6,
    credentials: records,
    parameters: {
      operation: "executeQuery",
      query: put,
      options: {
        queryReplacement:
          "={{ [$json.body.kind, $json.body.table ?? null, $json.body.text || '', JSON.stringify($json.body.facts || {})] }}",
      },
    },
  },
  {
    // 메뉴가 바뀌었다는 알림만 다음으로 넘긴다. 나머지는 여기서 끝난다
    name: "메뉴가 바뀐 것만",
    type: "n8n-nodes-base.code",
    typeVersion: 2,
    parameters: { jsCode: "return $('알림 받기').all().filter((item) => item.json.body.kind === 'menu_changed');" },
  },
  {
    // 기본 화면을 다시 만들어 재는 일은 파이썬이 한다. 이 컴퓨터에서 'uv run hook.py'가 켜져 있어야 한다
    name: "기본 화면 검사",
    type: "n8n-nodes-base.httpRequest",
    typeVersion: 4.2,
    parameters: { method: "POST", url: hook, options: { timeout: 120000 } },
  },
  {
    name: "검사 결과 넣기",
    type: "n8n-nodes-base.postgres",
    typeVersion: 2.6,
    credentials: records,
    parameters: {
      operation: "executeQuery",
      query: put,
      options: {
        queryReplacement:
          "={{ ['screen_check', null, $json.text || '', JSON.stringify({ passed: $json.pass, failed: $json.failed_count })] }}",
      },
    },
  },
];

const nodes = boxes.map((box, index) => ({ id: `order-robot-${index + 1}`, position: [index * 220, 0], ...box }));
const connections = {};
for (let index = 0; index + 1 < nodes.length; index += 1) {
  connections[nodes[index].name] = { main: [[{ node: nodes[index + 1].name, type: "main", index: 0 }]] };
}
const workflow = {
  id: WORKFLOW,
  name: "주문 로봇: 알림 받아 넣고, 메뉴가 바뀌면 화면 검사",
  active: false,
  nodes,
  connections,
  settings: { executionOrder: "v1" },
};
const credentials = [
  {
    ...records.postgres,
    type: "postgres",
    data: {
      host: "db", port: 5432, database: "order_robot", user: "robot",
      password: process.env.ROBOT_DB_PASSWORD || "", ssl: "disable",
    },
  },
];

fs.mkdirSync(out, { recursive: true });
fs.writeFileSync(`${out}/workflow.json`, JSON.stringify([workflow]));
fs.writeFileSync(`${out}/credentials.json`, JSON.stringify(credentials));
