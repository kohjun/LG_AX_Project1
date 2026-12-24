// 말 알아듣기와 소리 내어 말하기. 브라우저에 들어 있는 기능을 쓴다.
// 알아듣기는 브라우저 회사의 음성 인식 서비스로 목소리를 보내므로 인터넷이 있어야 한다.

export const WHY = {
  unsupported: "이 브라우저는 말을 알아듣지 못해요. Chrome이나 Edge에서 열거나 휴대폰 화면에 글로 적어 주세요.",
  "not-allowed": "마이크를 쓸 수 있게 브라우저에서 허락해 주세요.",
  "service-not-allowed": "마이크를 쓸 수 있게 브라우저에서 허락해 주세요.",
  "audio-capture": "마이크를 찾지 못했어요. 마이크가 연결되어 있는지 봐 주세요.",
  "no-speech": "말소리가 들리지 않았어요. 다시 누르고 말해 주세요.",
  network: "말을 글로 바꾸는 서비스에 연결하지 못했어요. 휴대폰 화면에 글로 적어 주세요.",
  busy: "방금 듣던 것을 마치는 중이에요. 잠시 뒤에 다시 눌러 주세요.",
};

const kind = () => globalThis.SpeechRecognition ?? globalThis.webkitSpeechRecognition;

export const canListen = () => Boolean(kind());

/** 한 마디를 듣는다. heard(지금까지 들은 글)를 여러 번, 끝나면 done(들은 글)이나 failed(까닭)를 한 번 부른다. 그만 들으려면 돌려준 함수를 부른다. */
export function listen({ heard, done, failed }) {
  const Kind = kind();
  if (!Kind) {
    failed("unsupported");
    return () => {};
  }
  globalThis.upListening?.(); // 세탁기와 휴대폰이 함께 듣지 않게 한다
  const ear = new Kind();
  Object.assign(ear, { lang: "ko-KR", interimResults: true, continuous: false, maxAlternatives: 1 });
  let text = "";
  let over = false;
  const end = (tell) => {
    if (over) return;
    over = true;
    if (globalThis.upListening === stop) globalThis.upListening = null;
    tell();
  };
  const stop = () => ear.stop();
  ear.onresult = (event) => {
    text = Array.from(event.results, (result) => result[0].transcript).join("");
    if (!over) heard(text);
  };
  ear.onerror = (event) => {
    if (event.error === "aborted") return end(() => done(""));
    end(() => failed(event.error in WHY ? event.error : "network"));
  };
  ear.onend = () => end(() => (text.trim() ? done(text.trim()) : failed("no-speech")));
  try {
    ear.start();
  } catch {
    end(() => failed("busy"));
    return () => {};
  }
  globalThis.upListening = stop;
  return stop;
}

/** 세탁기가 소리 내어 말한다. 말할 수 없는 브라우저에서는 아무 일도 하지 않는다. */
export function speak(text) {
  const voice = globalThis.speechSynthesis;
  if (!voice || !globalThis.SpeechSynthesisUtterance) return;
  voice.cancel();
  const line = new SpeechSynthesisUtterance(text.replace(/\(예:[^)]*\)/g, ""));
  line.lang = "ko-KR";
  voice.speak(line);
}
