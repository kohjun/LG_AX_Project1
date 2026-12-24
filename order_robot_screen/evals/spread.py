"""흔들림. 같은 채점을 여러 번 돌린 점수를 모아, 점수와 틀리는 문제가 얼마나 달라지는지 본다.

    uv run evals/spread.py 6 7 8 9 10 11     score_log의 그 번호들을 견준다
    uv run evals/spread.py --last 5          가장 최근의 본 채점 다섯 번

AI의 답은 돌릴 때마다 달라진다. 한 번 잰 점수로는 고친 것이 나아진 것인지 그저 흔들린 것인지 알 수 없다.
여러 번 돌릴 때는 받아 둔 답을 쓰지 않게 `uv run evals/score.py --with ai --db --answers out/runs/1.json`처럼 번마다 다른 파일을 댄다.

문제의 말은 내놓지 않는다. 번호와 갈래, 틀린 횟수만 낸다.
"""

from __future__ import annotations

import re
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

_MEDIAN = re.compile(r"가운데 값 ([0-9.]+)초")
_SLOWEST = re.compile(r"가장 느린 (?:것|터치) ([0-9.]+)초")


def spread(runs: list[dict]) -> dict:
    """runs는 db.scores가 돌려준 줄들. 같은 문제 묶음을 같은 방법으로 잰 것이어야 뜻이 있다."""
    if not runs:
        return {"runs": [], "missed": [], "always": 0, "total": 0}
    told = []
    for run in runs:
        speed = next((gate["got"] for gate in run["gates"] if gate["name"] == "속도(새 말)"), "")
        median, slowest = _MEDIAN.search(speed), _SLOWEST.search(speed)
        told.append({
            "id": run["id"], "maker": run["maker"], "done": run["done"], "total": run["total"], "pass": run["passed"],
            "missed": [row["id"] for row in run["rows"] if not row["done"]],
            "gates_failed": [gate["name"] for gate in run["gates"] if gate["pass"] is False],
            "median_sec": float(median.group(1)) if median else None,
            "slowest_sec": float(slowest.group(1)) if slowest else None,
        })
    kinds = {row["id"]: row["kind"] for run in runs for row in run["rows"]}
    counts: dict[str, int] = {}
    for run in told:
        for problem in run["missed"]:
            counts[problem] = counts.get(problem, 0) + 1
    missed = [{"id": problem, "kind": kinds[problem], "times": times} for problem, times in sorted(counts.items(), key=lambda each: (-each[1], each[0]))]
    scores = [run["done"] for run in told]
    return {
        "runs": told, "missed": missed, "total": told[0]["total"],
        "low": min(scores), "high": max(scores), "mean": round(statistics.mean(scores), 2),
        "always": sum(1 for problem in kinds if problem not in counts),  # 한 번도 틀리지 않은 문제의 수
        "same": len({(run["maker"], run["total"]) for run in told}) == 1,
    }


def report(result: dict) -> str:
    if not result["runs"]:
        return "견줄 점수가 없습니다."
    lines = [f"{len(result['runs'])}번 잰 것"]
    for run in result["runs"]:
        speed = f" / 새 말 가운데 값 {run['median_sec']}초" if run["median_sec"] is not None else ""
        verdict = {True: "합격", False: "불합격", None: "-"}[run["pass"]]
        lines.append(f"  {run['id']:>3}번  {run['done']}/{run['total']}  {verdict}  틀림: {', '.join(run['missed']) or '없음'}{speed}  ({run['maker']})")
    lines.append("")
    lines.append(f"점수: 가장 낮은 것 {result['low']}, 가장 높은 것 {result['high']}, 평균 {result['mean']} (모두 {result['total']}문제)")
    lines.append(f"한 번도 틀리지 않은 문제: {result['always']}개")
    if result["missed"]:
        lines.append("한 번이라도 틀린 문제")
        for each in result["missed"]:
            lines.append(f"  {each['id']}  {each['kind']}  {len(result['runs'])}번 가운데 {each['times']}번")
    if not result["same"]:
        lines.append("\n주의: 답한 것이나 문제 수가 다른 점수가 섞여 있습니다. 같은 것끼리 견줘야 합니다.")
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    from core import db

    last = None
    if len(argv) == 2 and argv[0] == "--last" and argv[1].isdigit():
        last = int(argv[1])
    elif not argv or not all(arg.isdigit() for arg in argv):
        print(__doc__)
        return 2
    with db.connect() as conn:
        found = db.scores(conn, "exam", 500)
    if last is not None:
        runs = found[:last]
    else:
        wanted = [int(arg) for arg in argv]
        runs = [run for run in found if run["id"] in wanted]
        missing = sorted(set(wanted) - {run["id"] for run in runs})
        if missing:
            print(f"score_log에 본 채점으로 적힌 것이 없는 번호: {', '.join(map(str, missing))}")
            return 1
    print(report(spread(sorted(runs, key=lambda run: run["id"]))))
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
