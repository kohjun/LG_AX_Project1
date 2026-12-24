"""안전 검사기. 기능 코드를 실행하지 않고 읽어서, 허용한 것만 들어 있는지 확인한다.

나쁜 것을 찾아내지 않고 좋은 것만 지나가게 한다. 빠뜨린 금지는 뚫리지만, 빠뜨린 허용은 막힐 뿐이다.
통과한 코드는 반드시 끝난다(while과 재귀가 없고, 반복은 겹친 것까지 곱해 100번이 최대).
계산해 봐야 아는 값은 여기서 알 수 없으므로 가상 가전이 실행할 때 한 번 더 막는다.

파일 검사: uv run -m core.checker features/night_spin.py
"""

from __future__ import annotations

import ast
import inspect
import re
import sys
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path

from core.limits import Blocked
from core.washer import Controls

APPLIANCES: dict[str, type] = {"washer": Controls}  # 새 가전은 여기에 더한다

MAX_CHARS = 4000
MAX_LINES = 60
MAX_STATEMENTS = 60
MAX_DEPTH = 40
MAX_REPEAT = 100
MAX_NUMBER = 10_000
MAX_TEXT = 300

FREE = (ast.If, ast.Break, ast.Continue, ast.Return, ast.Expr, ast.Pass, ast.IfExp, ast.BoolOp)
MATH = (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod)
SYMBOLS = (ast.operator, ast.cmpop, ast.boolop, ast.unaryop, ast.expr_context)  # 쓰는 쪽 규칙에서 확인한다
NUMBER_TYPES = (int, float, bool, "int", "float", "bool")
TEXT_SHAPE = re.compile(r"0?\d{0,2}(\.\d)?[df]?")  # :02d, :.1f 정도만
LABELS = {
    "While": "while(끝나지 않을 수 있음)",
    "Import": "import",
    "ImportFrom": "import",
    "Try": "try(멈춤을 무시할 수 있음)",
    "FunctionDef": "함수 안의 def",
    "ClassDef": "class",
    "Lambda": "lambda",
    "ListComp": "한 줄 목록 만들기",
    "Global": "global",
    "Yield": "yield",
    "Subscript": "[ ]로 꺼내기",
    "Dict": "{ } 묶음",
}


@dataclass(frozen=True, order=True)
class Problem:
    line: int  # 0이면 코드 전체의 문제
    message: str

    def __str__(self) -> str:
        return f"{self.line}번째 줄: {self.message}" if self.line else self.message


@dataclass(frozen=True)
class CheckResult:
    problems: tuple[Problem, ...]

    @property
    def ok(self) -> bool:
        return not self.problems


class Rejected(Exception):
    """검사를 통과하지 못한 코드를 불러오려고 했다."""

    def __init__(self, result: CheckResult) -> None:
        super().__init__("\n".join(map(str, result.problems)))
        self.result = result


def check(source: str, appliances: Sequence[str] = ("washer",)) -> CheckResult:
    """코드를 읽어 문제를 모두 찾는다. 기능은 appliances에 적은 가전을 그 순서대로 받는다."""
    return CheckResult(_inspect(source, appliances)[1])


def load(source: str, appliances: Sequence[str] = ("washer",)) -> Callable[..., None]:
    """검사를 통과한 코드만 함수로 바꿔 준다. 코드가 쓸 수 있는 바깥 이름은 range 하나다."""
    program, problems = _inspect(source, appliances)
    if program is None:
        raise Rejected(CheckResult(problems))
    names: dict = {"__builtins__": {"range": range}}
    exec(program, names)
    return names["feature"]


def _inspect(source: str, appliances: Sequence[str]):
    """검사한 것과 실행할 것이 달라지지 않도록, 읽은 나무를 그대로 실행 파일로 만든다."""
    if isinstance(appliances, str):
        appliances = (appliances,)
    controls = [APPLIANCES[name] for name in appliances]
    if len(source) > MAX_CHARS or len(source.splitlines()) > MAX_LINES:
        return None, (Problem(0, f"코드는 {MAX_LINES}줄, {MAX_CHARS}자까지만 됨"),)
    try:
        tree = ast.parse(source)
        problems = _read(tree, controls, appliances)
        program = None if problems else compile(tree, "<feature>", "exec")
    except SyntaxError as error:
        return None, (Problem(error.lineno or 0, f"문법 오류: {error.msg}"),)
    except (ValueError, RecursionError, MemoryError):
        return None, (Problem(0, "너무 복잡해서 읽을 수 없는 코드"),)
    return program, tuple(sorted(set(problems)))


def _read(tree: ast.Module, controls: list[type], appliances: Sequence[str]) -> list[Problem]:
    body = tree.body[1:] if ast.get_docstring(tree, clean=False) is not None else tree.body
    extra = [node for node in body if not isinstance(node, ast.FunctionDef)] or body[1:]
    if extra or not body:
        return [Problem(node.lineno, "feature 함수 하나만 있어야 함") for node in extra] or [
            Problem(0, "feature 함수 하나가 있어야 함")
        ]
    function = body[0]
    if function.name != "feature":
        return [Problem(function.lineno, "함수 이름은 feature여야 함")]
    given = function.args
    hidden = (
        given.posonlyargs, given.kwonlyargs, given.vararg, given.kwarg, given.defaults,
        function.decorator_list, function.returns, getattr(function, "type_params", None),
        [arg for arg in given.args if arg.annotation],
    )  # fmt: skip
    if any(hidden) or len(given.args) != len(controls):
        return [Problem(function.lineno, f"feature는 가전만 받아야 함: {', '.join(appliances)}")]
    return _Reader(function, dict(zip([arg.arg for arg in given.args], controls))).read()


class _Reader:
    """feature 함수 하나를 읽는다. 규칙이 없는 문법은 모두 문제로 적는다."""

    def __init__(self, function: ast.FunctionDef, controls: dict[str, type]) -> None:
        self.function = function
        self.controls = controls  # 받는 이름 → 그 가전의 손잡이
        self.reserved = {*controls, "range", "feature"}
        self.problems: list[Problem] = []
        self.parents: dict[ast.AST, ast.AST] = {}
        self.lines: dict[ast.AST, int] = {}
        self.values: dict[str, list[ast.AST | None]] = {}  # 변수에 담기는 값들. None은 숫자
        self.numbers: set[str] = set()
        self.rules = {
            ast.Name: self._name,
            ast.Attribute: self._attribute,
            ast.Call: self._call,
            ast.keyword: self._keyword,
            ast.For: self._for,
            ast.Assign: self._assign,
            ast.AugAssign: self._math,
            ast.BinOp: self._math,
            ast.UnaryOp: self._unary,
            ast.Compare: self._compare,
            ast.Tuple: self._list,
            ast.List: self._list,
            ast.Constant: self._constant,
            ast.JoinedStr: self._text,
            ast.FormattedValue: self._slot,
        }

    def read(self) -> list[Problem]:
        too_big = self._collect()
        if too_big:
            return [Problem(0, too_big)]
        for name in self.controls:
            if name.startswith("__") or name in {"range", "feature"}:
                self._add(self.function, f"쓸 수 없는 변수 이름: {name}")
        self._find_numbers()
        for node in self.lines:
            rule = self.rules.get(type(node))
            if rule:
                rule(node)
        return self.problems

    def _add(self, node: ast.AST, message: str) -> None:
        self.problems.append(Problem(self.lines.get(node, self.function.lineno), message))

    def _collect(self) -> str | None:
        """모든 조각의 줄 번호와 부모를 적는다. 허용하지 않은 문법은 적고 그 안은 읽지 않는다."""
        statements = 0
        waiting = [(node, self.function, self.function.lineno, 1) for node in self.function.body]
        while waiting:
            node, parent, line, depth = waiting.pop()
            if isinstance(node, SYMBOLS):
                continue
            line = getattr(node, "lineno", line)
            self.parents[node], self.lines[node] = parent, line
            statements += isinstance(node, ast.stmt)
            if depth > MAX_DEPTH:
                return "코드가 너무 복잡함"
            if statements > MAX_STATEMENTS:
                return f"할 일은 {MAX_STATEMENTS}개까지만 됨"
            if type(node) not in self.rules and not isinstance(node, FREE):
                kind = type(node).__name__
                self._add(node, f"쓸 수 없는 문법: {LABELS.get(kind, kind)}")
                continue
            waiting += [(child, node, line, depth + 1) for child in ast.iter_child_nodes(node)]
        return None

    # 숫자인지 알아보기 -------------------------------------------------------

    def _find_numbers(self) -> None:
        """담기는 값이 모두 숫자인 변수만 남긴다. 모르는 것은 숫자가 아니라고 본다."""
        for node in self.lines:
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        self.values.setdefault(target.id, []).append(node.value)
            elif isinstance(node, ast.AugAssign) and isinstance(node.target, ast.Name):
                self.values.setdefault(node.target.id, []).append(node.value)
            elif isinstance(node, ast.For) and isinstance(node.target, ast.Name):
                items = node.iter.elts if isinstance(node.iter, (ast.Tuple, ast.List)) else [None]
                self.values.setdefault(node.target.id, []).extend(items)
        self.numbers = set(self.values)
        while True:
            wrong = {n for n in self.numbers if not all(v is None or self._is_number(v) for v in self.values[n])}
            if not wrong:
                return
            self.numbers -= wrong

    def _is_number(self, node: ast.AST) -> bool:
        if isinstance(node, ast.Constant):
            return isinstance(node.value, (int, float))
        if isinstance(node, ast.Name):
            return node.id in self.numbers
        if isinstance(node, ast.Call):
            method = self._method(node.func)
            return bool(method) and inspect.signature(method).return_annotation in NUMBER_TYPES
        if isinstance(node, ast.UnaryOp):
            return isinstance(node.op, ast.Not) or self._is_number(node.operand)
        if isinstance(node, ast.BoolOp):
            return all(map(self._is_number, node.values))
        if isinstance(node, ast.IfExp):
            return self._is_number(node.body) and self._is_number(node.orelse)
        return isinstance(node, (ast.BinOp, ast.Compare))

    def _method(self, node: ast.AST) -> Callable | None:
        """washer.spin처럼 가전의 열린 동작이면 그 함수를 돌려준다."""
        if not isinstance(node, ast.Attribute) or not isinstance(node.value, ast.Name):
            return None
        if node.value.id not in self.controls or node.attr.startswith("_"):
            return None
        return getattr(self.controls[node.value.id], node.attr, None)

    # 문법마다의 규칙 ---------------------------------------------------------

    def _name(self, node: ast.Name) -> None:
        parent = self.parents[node]
        if isinstance(node.ctx, ast.Store):
            if node.id in self.reserved or node.id.startswith("__"):
                self._add(node, f"쓸 수 없는 변수 이름: {node.id}")
        elif isinstance(parent, ast.Call) and parent.func is node:
            pass  # _call에서 확인한다
        elif node.id in self.controls:
            if not isinstance(parent, ast.Attribute):
                self._add(node, f"가전 자체를 다른 곳에 담거나 넘길 수 없음: {node.id}")
        elif node.id not in self.values:
            self._add(node, f"모르는 이름: {node.id}")

    def _attribute(self, node: ast.Attribute) -> None:
        parent = self.parents[node]
        if not isinstance(node.ctx, ast.Load):
            return  # _assign에서 확인한다
        if not self._method(node):
            self._add(node, f"허용하지 않은 동작: {node.attr}")
        elif not (isinstance(parent, ast.Call) and parent.func is node):
            self._add(node, f"동작은 바로 불러야 함: {node.attr}(...)")

    def _call(self, node: ast.Call) -> None:
        if isinstance(node.func, ast.Name):
            loop = self.parents[node]
            if node.func.id != "range" or not (isinstance(loop, ast.For) and loop.iter is node):
                self._add(node, f"허용하지 않은 함수: {node.func.id}")
            return
        method = self._method(node.func)
        if not method:
            if not isinstance(node.func, ast.Attribute):
                self._add(node, "허용하지 않은 부르기")
            return
        if any(isinstance(arg, ast.Starred) for arg in node.args) or any(k.arg is None for k in node.keywords):
            return  # 다른 규칙에서 이미 막았다
        action, names = node.func.attr, list(inspect.signature(method).parameters)[1:]
        given = dict(zip(names, node.args))
        named = {keyword.arg: keyword.value for keyword in node.keywords}
        if len(node.args) > len(names) or given.keys() & named.keys() or given.keys() | named.keys() != set(names):
            self._add(node, f"{action}에 넣을 값: {', '.join(names) or '없음'}")
            return
        limits = getattr(self.controls[node.func.value.id], "_limits", {}).get(action, {})
        for name, value in {**given, **named}.items():
            if name not in limits:
                continue
            if not self._is_number(value):
                self._add(value, f"{limits[name].label}에는 숫자가 와야 함")
            for number in _possible(value):
                try:
                    limits[name].check(number)
                except Blocked as error:
                    self._add(value, str(error))

    def _keyword(self, node: ast.keyword) -> None:
        if node.arg is None:
            self._add(node, "**로 값을 넘길 수 없음")

    def _for(self, node: ast.For) -> None:
        if not isinstance(node.target, ast.Name):
            self._add(node, "반복 변수는 하나만 됨")
        total, loop = 1, node
        while loop is not self.function:
            if isinstance(loop, ast.For):
                times = _times(loop)
                if times is None:
                    if loop is node:
                        self._add(node, "반복 횟수는 range(3)이나 (400, 800)처럼 숫자로 적어야 함")
                    return
                total *= times
            loop = self.parents[loop]
        if total > MAX_REPEAT:
            self._add(node, f"반복은 겹친 것까지 곱해 {MAX_REPEAT}번까지만 됨: {total}번")

    def _assign(self, node: ast.Assign) -> None:
        if not all(isinstance(target, ast.Name) for target in node.targets):
            self._add(node, "변수 하나에만 대입할 수 있음")

    def _math(self, node: ast.BinOp | ast.AugAssign) -> None:
        if isinstance(node, ast.BinOp):
            left, right = node.left, node.right
        else:
            left, right = node.target, node.value
            if not isinstance(left, ast.Name):
                self._add(node, "변수 하나에만 대입할 수 있음")
                return
        if isinstance(node.op, ast.Pow):
            self._add(node, "거듭제곱은 쓸 수 없음")
        elif not isinstance(node.op, MATH):
            self._add(node, "덧셈, 뺄셈, 곱셈, 나눗셈, 나머지만 됨")
        elif not self._is_number(left) or not self._is_number(right):
            self._add(node, "계산은 숫자끼리만 됨")
        elif isinstance(node.op, ast.Mult) and not (_literal(left) or _literal(right)):
            self._add(node, "곱셈은 한쪽이 직접 적은 숫자여야 함")
        elif isinstance(node.op, (ast.Div, ast.FloorDiv, ast.Mod)) and not _literal(right):
            self._add(node, "나눗셈은 뒤쪽이 직접 적은 숫자여야 함")

    def _unary(self, node: ast.UnaryOp) -> None:
        if isinstance(node.op, ast.USub):
            if not self._is_number(node.operand):
                self._add(node, "계산은 숫자끼리만 됨")
        elif not isinstance(node.op, ast.Not):
            self._add(node, "-와 not만 앞에 붙일 수 있음")

    def _compare(self, node: ast.Compare) -> None:
        for op, right in zip(node.ops, node.comparators):
            if isinstance(op, (ast.In, ast.NotIn)):
                text = isinstance(right, ast.Constant) and isinstance(right.value, str)
                if not text and not isinstance(right, (ast.Tuple, ast.List)):
                    self._add(node, "in 뒤에는 직접 적은 목록이나 글자만 올 수 있음")
            elif isinstance(op, (ast.Is, ast.IsNot)):
                if not (isinstance(right, ast.Constant) and right.value in (None, True, False)):
                    self._add(node, "is 뒤에는 None, True, False만 올 수 있음")

    def _list(self, node: ast.Tuple | ast.List) -> None:
        parent = self.parents[node]
        in_loop = isinstance(parent, ast.For) and parent.iter is node
        in_compare = isinstance(parent, ast.Compare) and any(
            right is node and isinstance(op, (ast.In, ast.NotIn)) for op, right in zip(parent.ops, parent.comparators)
        )
        if not isinstance(node.ctx, ast.Load):
            return  # _assign과 _for에서 확인한다
        if not in_loop and not in_compare:
            self._add(node, "목록은 for와 in 뒤에만 쓸 수 있음")
        elif not all(_literal(item, (int, float, str)) for item in node.elts):
            self._add(node, "목록에는 직접 적은 숫자와 글자만 넣을 수 있음")

    def _constant(self, node: ast.Constant) -> None:
        value = node.value
        if isinstance(value, str):
            if len(value) > MAX_TEXT:
                self._add(node, f"글자는 {MAX_TEXT}자까지만 됨")
        elif isinstance(value, (int, float)):
            if not abs(value) <= MAX_NUMBER:
                self._add(node, f"너무 큰 수: {MAX_NUMBER}까지만 됨")
        elif value is not None:
            self._add(node, "숫자, 글자, True, False, None만 쓸 수 있음")

    def _text(self, node: ast.JoinedStr) -> None:
        parent = self.parents[node]
        if isinstance(parent, ast.FormattedValue) and parent.format_spec is node:
            shape = "".join(str(part.value) if isinstance(part, ast.Constant) else "?" for part in node.values)
            if not TEXT_SHAPE.fullmatch(shape):
                self._add(node, "글자 모양은 :02d나 :.1f처럼 짧은 것만 됨")
            return
        while not isinstance(parent, ast.stmt):
            if isinstance(parent, ast.Call) and getattr(parent.func, "attr", "") == "notify":
                return
            parent = self.parents[parent]
        self._add(node, "f-문자열은 notify 안에만 쓸 수 있음")

    def _slot(self, node: ast.FormattedValue) -> None:
        if node.conversion != -1:
            self._add(node, "글자 모양은 :02d나 :.1f처럼 짧은 것만 됨")


def _literal(node: ast.AST, kinds: tuple[type, ...] = (int, float)) -> bool:
    """코드에 직접 적은 값 하나인가. 조건이나 계산이 섞이면 아니다."""
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        node, kinds = node.operand, (int, float)
    return isinstance(node, ast.Constant) and isinstance(node.value, kinds)


def _possible(node: ast.AST) -> list:
    """직접 적은 값들. a if b else c는 두 쪽을 모두 본다. 한계를 미리 확인할 때만 쓴다."""
    if isinstance(node, ast.IfExp):
        return _possible(node.body) + _possible(node.orelse)
    return [ast.literal_eval(node)] if _literal(node) else []


def _times(loop: ast.For) -> int | None:
    """반복 횟수. 코드만 읽어서 알 수 없으면 None."""
    if isinstance(loop.iter, (ast.Tuple, ast.List)):
        return len(loop.iter.elts)
    call = loop.iter
    if not isinstance(call, ast.Call) or not isinstance(call.func, ast.Name) or call.func.id != "range":
        return None
    if call.keywords or not all(_literal(arg, (int,)) for arg in call.args):
        return None
    numbers = [ast.literal_eval(arg) for arg in call.args]
    try:
        return len(range(*numbers))
    except (TypeError, ValueError, OverflowError):
        return None


def _main(paths: list[str]) -> Iterator[bool]:
    for path in paths:
        result = check(Path(path).read_text(encoding="utf-8"))
        print(f"{path}: {'통과' if result.ok else f'문제 {len(result.problems)}개'}")
        for problem in result.problems:
            print(f"  {problem}")
        yield result.ok


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(0 if all(list(_main(sys.argv[1:]))) else 1)
