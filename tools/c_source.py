"""Small, offset-preserving C source helpers for the offline checks."""

import re


_C_NONCODE = re.compile(r'/\*.*?(?:\*/|\Z)|//(?:\\\r?\n|[^\r\n])*|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'', re.S)
_DIRECTIVE = re.compile(r"[ \t]*#[ \t]*([A-Za-z]+)\b(.*)")
_TOKEN = re.compile(r"[A-Za-z_]\w*|(?:0[xX][0-9a-fA-F]+|\d+)[UuLl]*")


def _blank(text: str) -> str:
    return re.sub(r"[^\r\n]", " ", text)


def mask_c(source: str, *, literals: bool = False) -> str:
    """Keep line and column offsets while masking comments and, optionally, literals."""
    return _C_NONCODE.sub(
        lambda m: _blank(m[0]) if literals or m[0].startswith("/") else m[0],
        source,
    )


def iter_comments(source: str):
    for match in _C_NONCODE.finditer(source):
        if match[0].startswith("/"):
            yield match


def int_literal(expr: str) -> int | None:
    match = re.fullmatch(r"([+-]?)\s*(0[xX][0-9a-fA-F]+|0[0-7]*|[1-9]\d*)[UuLl]*", expr.strip())
    if not match or len(match[2]) > 24:
        return None
    sign, digits = match.groups()
    base = 16 if digits.lower().startswith("0x") else (8 if digits.startswith("0") else 10)
    return (-1 if sign == "-" else 1) * int(digits, base)


def _unwrap(expr: str) -> str:
    while expr.startswith("(") and closing_delimiter(expr, 0, "(", ")") == len(expr) - 1:
        expr = expr[1:-1].strip()
    return expr


def active_c(source: str, *, definite: bool = False, comments: bool = False,
             symbols: dict[str, bool] | None = None) -> str:
    """Mask known inactive branches. Unknown branches remain visible unless definite=True."""
    clean = mask_c(source)
    known = {"HOST_TEST": False} if symbols is None else symbols
    state: bool | None = True
    stack: list[tuple[bool | None, bool | None]] = []
    output = []

    def both(a: bool | None, b: bool | None) -> bool | None:
        return False if a is False or b is False else (True if a is True and b is True else None)

    def negate(value: bool | None) -> bool | None:
        return None if value is None else not value

    def condition(op: str, expr: str) -> bool | None:
        expr = _unwrap(expr.strip())
        if op in {"ifdef", "ifndef"}:
            val = known.get(expr)
            return negate(val) if op == "ifndef" else val
        m = re.fullmatch(r"(!?)\s*defined\s*(?:\(\s*(\w+)\s*\)|(\w+))", expr)
        if m:
            val = known.get(m[2] or m[3])
            return negate(val) if m[1] else val
        val = int_literal(expr)
        return None if val is None else bool(val)

    for raw, line in zip(source.splitlines(keepends=True), clean.splitlines(keepends=True)):
        directive = _DIRECTIVE.match(line)
        op = directive[1] if directive else ""
        if op in {"if", "ifdef", "ifndef"}:
            test = condition(op, directive[2])
            stack.append((state, test))
            state = both(state, test)
        elif op in {"elif", "else"} and stack:
            parent, taken = stack[-1]
            test = True if op == "else" else condition(op, directive[2])
            state = both(parent, both(negate(taken), test))
            stack[-1] = (parent, negate(both(negate(taken), negate(test))))
        elif op == "endif" and stack:
            state, _ = stack.pop()
        else:
            visible = state is True or (state is None and not definite)
            output.append((raw if comments else line) if visible else _blank(line))
            continue
        output.append(_blank(line))
    return "".join(output)


def object_macros(source: str) -> dict[str, str]:
    """Resolve only complete simple values. Conflicting or complex definitions stay unknown."""
    found: dict[str, set[str | None]] = {}
    for m in re.finditer(r"(?m)^[ \t]*#[ \t]*(define|undef)[ \t]+([A-Za-z_]\w*)([^\r\n]*)", source):
        expr = _unwrap(m[3].strip())
        value = expr if m[1] == "define" and _TOKEN.fullmatch(expr) else None
        found.setdefault(m[2], set()).add(value)
    return {name: next(iter(values)) for name, values in found.items() if len(values) == 1 and None not in values}


def resolve_token(expr: str, macros: dict[str, str]) -> str:
    token = _unwrap(expr.strip())
    seen = set()
    while token in macros and token not in seen:
        seen.add(token)
        token = macros[token]
    return token


def closing_delimiter(code: str, start: int, opening: str, closing: str) -> int | None:
    depth = 0
    for i in range(start, len(code)):
        if code[i] == opening:
            depth += 1
        elif code[i] == closing:
            depth -= 1
            if depth == 0:
                return i
    return None


def function_spans(code: str, name: str, returns: str = r"\w+") -> list[tuple[int, int]]:
    pattern = rf"\b(?:{returns})\s+{re.escape(name)}\s*\([^;{{}}]*\)\s*\{{"
    spans = []
    for match in re.finditer(pattern, code):
        end = closing_delimiter(code, match.end() - 1, "{", "}")
        if end is not None:
            spans.append((match.end(), end))
    return spans


def split_args(args: str) -> list[str]:
    if not args.strip():
        return []
    code = mask_c(args, literals=True)
    depth = 0
    start = 0
    result = []
    for i, ch in enumerate(code):
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        elif ch == "," and depth == 0:
            result.append(args[start:i].strip())
            start = i + 1
    result.append(args[start:].strip())
    return result


def iter_calls(source: str, names: str):
    """Yield (name, offset, args) for overt calls in lexical C code."""
    code = mask_c(source, literals=True)
    for match in re.finditer(rf"\b({names})\s*\(", code):
        end = closing_delimiter(code, match.end() - 1, "(", ")")
        if end is not None and not re.match(r"\s*\{", code[end + 1:]):
            yield match[1], match.start(), split_args(source[match.end():end])

def if_arms(code: str) -> list[tuple[int, int, int, bool]]:
    """Return offset ranges for explicit braced then/else arms."""
    arms = []
    for match in re.finditer(r"\bif\s*\(", code):
        end = closing_delimiter(code, match.end() - 1, "(", ")")
        if end is None:
            continue
        start = end + 1
        brace = re.match(r"\s*\{", code[start:])
        if not brace:
            continue
        first = start + brace.end() - 1
        last = closing_delimiter(code, first, "{", "}")
        if last is None:
            continue
        arms.append((first, last, match.start(), True))
        otherwise = re.match(r"\s*else\s*\{", code[last + 1:])
        if otherwise:
            first = last + otherwise.end()
            last = closing_delimiter(code, first, "{", "}")
            if last is not None:
                arms.append((first, last, match.start(), False))
    return arms
