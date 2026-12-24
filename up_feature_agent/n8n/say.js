// 상태마다 사람에게 보낼 말을 만든다. n8n의 Code 상자 안에서 돈다.
// 맨 위에 bake.js가 한 줄을 붙인다: const to = "<.env의 UP_NOTIFY_URL>";  비어 있으면 아무것도 보내지 않는다.
const short = (text, most) => (text.length > most ? text.slice(0, most - 1) + "…" : text);
// 쓰는 모습을 보고 에이전트가 먼저 고친 것인가. 고객이 부탁한 일이 아니므로 '부탁하신'이라고 말하지 않는다
const watched = (r) => r.source === "사용 기록";
const say = {
  "되묻는 중": (r) => `세탁기 기능을 만들다가 여쭤볼 것이 생겼어요. 앱에서 대답해 주세요.\n부탁하신 말: ${short(r.text, 120)}`,
  "승인 대기": (r) =>
    watched(r)
      ? `쓰시는 모습을 보고 '${r.title}' 기능을 고쳐 봤어요. 앱에서 달라지는 것을 보고 바꿀지 정해 주세요.`
      : `'${r.title}' 기능이 준비됐어요. 앱에서 시간표를 보고 세탁기에 넣을지 정해 주세요.`,
  "못 만듦": (r) => `부탁하신 기능은 만들지 못했어요.\n부탁하신 말: ${short(r.text, 120)}` + (r.why ? `\n까닭: ${short(r.why, 300)}` : ""),
  "설치됨": (r) => (watched(r) ? `'${r.title}' 기능을 고친 것으로 바꿨어요.` : `'${r.title}' 기능을 세탁기에 넣었어요.`),
  "되돌림": (r) => (watched(r) ? `고친 '${r.title}' 기능을 되돌렸어요.` : `'${r.title}' 기능을 세탁기에서 뺐어요.`),
  // 세탁기가 도는 중에 휴대폰으로 보낸 알림. title 칸에 가상 세탁기의 시계가 온다
  "알림": (r) => `세탁기가 알려 드려요: ${short(r.text, 200)}` + (r.title ? ` (세탁기 시계 ${r.title})` : ""),
};

if (!to) {
  return [];
}
// 받는 곳마다 글을 담는 칸의 이름이 다르다. Discord는 content, Slack과 Google Chat은 text다.
const discord = /^https:\/\/(discord|discordapp)\.com\//.test(to);
return $input
  .all()
  .filter((item) => say[item.json.status])
  .map((item) => {
    const message = say[item.json.status](item.json);
    return { json: { id: item.json.id, to, body: discord ? { content: message } : { text: message } } };
  });
