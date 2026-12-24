"""n8n이 부르는 창구. 지금 메뉴판으로 기본 화면을 다시 만들어 검사한 결과를 돌려준다.

    uv run hook.py            http://127.0.0.1:8765 에서 기다린다. 끌 때는 Ctrl+C
    uv run hook.py 8800       포트를 바꿔서

    GET  /health    살아 있는지
    POST /check     기본 화면 검사. 메뉴판은 데이터베이스에서 읽고, 데이터베이스가 꺼져 있으면 파일에서 읽는다

검사는 파이썬이 해야 하는 일이라, n8n(Docker 안)이 이 창구를 불러서 시킨다(n8n 쪽 주소는 host.docker.internal:8765).
이 컴퓨터 안에서만 열린다. 주문이나 돈을 바꾸는 일은 여기에 없다.
"""

from __future__ import annotations

import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import check
from core.menu import Menu

PORT = 8765


def checked() -> dict:
    """기본 화면을 검사하고, 알림에 쓸 한 줄(text)을 붙여 돌려준다."""
    source = "database"
    try:
        from core import db

        with db.connect() as conn:
            menu = db.load_menu(conn)
    except Exception:  # 데이터베이스가 꺼져 있거나 메뉴판이 아직 없다
        menu, source = Menu.from_file(), "file"
    return summary(check.run(menu), source)


def summary(result: dict, source: str = "") -> dict:
    failed = result["failed"]
    text = f"기본 화면 {result['checked']}가지, {result['pages']}쪽 가운데 탈락 {len(failed)}가지."
    if failed:
        first = failed[0]
        why = first["fails"][0] if first["fails"] else {}
        text += f" 먼저 볼 곳: {first['lang']} {first['screen']} ({why.get('id', '')} {why.get('where', '')})".rstrip()
    return {"pass": result["pass"], "checked": result["checked"], "pages": result["pages"], "failed_count": len(failed),
            "failed": [{"screen": row["screen"], "lang": row["lang"]} for row in failed][:20], "text": text, "menu_from": source}


class Handler(BaseHTTPRequestHandler):
    def _answer(self, code: int, body: dict) -> None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:  # noqa: N802
        self._answer(200, {"ok": True}) if self.path == "/health" else self._answer(404, {"error": "없는 주소"})

    def do_POST(self) -> None:  # noqa: N802
        self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 65536))
        if self.path != "/check":
            self._answer(404, {"error": "없는 주소"})
            return
        try:
            self._answer(200, checked())
        except Exception as error:
            self._answer(500, {"error": type(error).__name__})

    def log_message(self, form: str, *args) -> None:
        print(f"{self.log_date_time_string()}  {form % args}")


class Server(ThreadingHTTPServer):
    """한 자리에 창구는 하나만. 윈도우에서는 그냥 두면 같은 자리를 두 프로그램이 함께 잡을 수 있다."""

    allow_reuse_address = False


def serve_in_background(port: int = PORT) -> ThreadingHTTPServer | None:
    """다른 프로그램(브라우저 화면) 안에서 창구를 함께 연다. 그 자리를 이미 누가 쓰고 있으면 None."""
    try:
        server = Server(("127.0.0.1", port), Handler)
    except OSError:
        return None
    threading.Thread(target=server.serve_forever, name="check-hook", daemon=True).start()
    return server


def main(argv: list[str]) -> int:
    if argv and not argv[0].isdigit():
        print(__doc__)
        return 2
    port = int(argv[0]) if argv else PORT
    try:
        server = Server(("127.0.0.1", port), Handler)
    except OSError:
        print(f"http://127.0.0.1:{port} 는 이미 쓰이고 있습니다. 브라우저 화면(app.py)이 켜져 있으면 창구도 이미 함께 열려 있습니다.")
        return 1
    print(f"기본 화면 검사 창구가 http://127.0.0.1:{port} 에서 기다립니다. 끌 때는 Ctrl+C")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("끕니다.")
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
