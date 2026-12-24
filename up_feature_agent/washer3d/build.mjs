// src를 묶어 dist에 낸다. washer3d.js와 phone.js는 화면(Streamlit)이 쓰고, washer3d.html은 두 번 눌러 바로 여는 모형이다.
import { copyFileSync, existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { build } from "esbuild";

// 상표 그림은 주인이 assets 폴더에 넣는다. 있으면 묶음 안에 넣고(data URL), 없으면 빈 글을 넣어 화면이 아무것도 그리지 않는다.
// 3D 세탁기에 찍는 것은 어두운 면에 쓰는 그림 하나다. UP_LOGO_DIR은 그림을 찾는 폴더를 바꾼다(시험용)
const logoFile = join(process.env.UP_LOGO_DIR || "assets", "lg_logo_on_dark.png");
const logo = existsSync(logoFile) ? `data:image/png;base64,${readFileSync(logoFile).toString("base64")}` : "";

// 첫 줄의 설명은 지우면 안 된다. Streamlit은 줄바꿈이 없는 글을 코드가 아니라 파일 이름으로 읽는다
const common = { bundle: true, minify: true, legalComments: "inline", write: false, charset: "utf8", target: "es2022", banner: { js: "// src를 묶은 파일. 고칠 때는 src를 고치고 npm run build" }, define: { LOGO_ON_DARK: JSON.stringify(logo) } };
const [inside, phone, alone] = await Promise.all([
  build({ ...common, entryPoints: ["src/index.js"], format: "esm" }),
  build({ ...common, entryPoints: ["src/phone-index.js"], format: "esm" }),
  build({ ...common, entryPoints: ["src/alone.js"], format: "iife" }),
]);
const css = readFileSync("src/style.css", "utf8");
const page = `<!doctype html>
<html lang="ko">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>부품으로 조립한 3D 드럼세탁기</title>
<style>html,body{height:100%;margin:0}${css}</style>
<body><script>${alone.outputFiles[0].text.replaceAll("</script", "<\\/script")}</script></body>
</html>
`;
mkdirSync("dist", { recursive: true });
writeFileSync("dist/washer3d.js", inside.outputFiles[0].text);
writeFileSync("dist/phone.js", phone.outputFiles[0].text);
writeFileSync("dist/washer3d.css", css);
copyFileSync("src/phone.css", "dist/phone.css");
writeFileSync("dist/washer3d.html", page);
console.log(logo ? `상표: ${logoFile}을 묶었다` : `상표: ${logoFile}이 없어 넣지 않았다`);
console.log(`washer3d.js ${Math.round(inside.outputFiles[0].text.length / 1024)}KB, phone.js ${Math.round(phone.outputFiles[0].text.length / 1024)}KB, washer3d.html ${Math.round(page.length / 1024)}KB`);
