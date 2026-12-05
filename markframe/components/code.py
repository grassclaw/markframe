"""Markdown-outwards code block component for markframe.

Variants:
- listing  : Transparent LaTeX/Tufte monograph listing (1.5px rules, cyan tick, line numbers, focus wash, margin notes).
- terminal : Quiet CLI transcript with recessed spec-style header, calm status pill, and crisp cmd vs stdout hierarchy.
- diff     : Semantic RFC unified diff with +N/-M header ledger, dual line numbers, and coral/teal 2px left ticks.
- split    : Two-column \\cmidrule side-by-side compare (Before/After or Spec/Output).
- native   : Pure GitHub-Flavored Markdown fenced code block (zero SVGs emitted; also powers copy_fallback).
"""

from __future__ import annotations

import re
from typing import Any, Callable, Optional

from markframe.native import _escape_sub_text, _flatten_single_line, _md_link
from markframe.registry import get_component, resolve_variant

CODE_WIDTH = 820
CODE_VARIANTS = get_component("code").variants
TERMINAL_KINDS = ("cmd", "out", "sep")
DIFF_OPS = ("+", "-", " ")

MeasureFn = Callable[..., float]
ColorFn = Callable[[dict[str, str], Optional[str], str], str]
EscFn = Callable[[str], str]
SafeUrlFn = Callable[[str], bool]

# Reject XML 1.0 illegal control chars plus non-characters U+FFFE/U+FFFF.
_CONTROL_CHAR_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ufffe\uffff]")
_LINE_SPLIT_RE = re.compile(r"\r\n|\n|\r")
_VALID_COLOR_NAMES = frozenset(
    {
        "bg", "card", "subcard", "chip", "border", "border_light", "fg",
        "muted", "dim", "cyan", "blue", "violet", "teal", "amber", "coral",
    }
)

_PY_KEYWORDS = frozenset(
    {
        "and", "as", "assert", "async", "await", "break", "class", "continue", "def", "del",
        "elif", "else", "except", "False", "finally", "for", "from", "global", "if", "import",
        "in", "is", "lambda", "None", "nonlocal", "not", "or", "pass", "raise", "return",
        "True", "try", "while", "with", "yield",
    }
)
_GO_RUST_JS_KEYWORDS = frozenset(
    {
        "async", "await", "break", "case", "chan", "const", "continue", "crate", "default",
        "defer", "else", "enum", "export", "extends", "false", "fn", "for", "from", "func",
        "function", "go", "if", "impl", "import", "in", "interface", "let", "loop", "map",
        "match", "mod", "mut", "new", "nil", "null", "package", "pub", "range", "ref",
        "return", "select", "self", "Self", "static", "struct", "switch", "this", "throw",
        "trait", "true", "try", "type", "typeof", "undefined", "unsafe", "use", "var",
        "where", "while",
    }
)
_SQL_KEYWORDS = frozenset(
    {
        "ALL", "AND", "AS", "ASC", "BY", "CREATE", "DELETE", "DESC", "DISTINCT", "DROP",
        "FROM", "GROUP", "HAVING", "IN", "INDEX", "INNER", "INSERT", "INTO", "IS", "JOIN",
        "LEFT", "LIMIT", "NOT", "NULL", "ON", "OR", "ORDER", "OUTER", "RIGHT", "SELECT",
        "SET", "TABLE", "UNION", "UPDATE", "VALUES", "WHERE",
    }
)

# Strictly linear O(N) single-branch JSON tokenizer: unclosed quotes consume to EOL in one pass.
_JSON_TOKEN_RE = re.compile(
    r'("(?:\\.|[^"\\])*(?:"(?:[ \t]*:)?)?|\b(?:true|false|null)\b|-?\b\d+(?:\.\d+)?\b)'
)
_YAML_KEY_RE = re.compile(r"^([ \t]*)([A-Za-z0-9_.-]+)([ \t]*:)(.*)$")
_TOML_KEY_RE = re.compile(r"^([ \t]*)([A-Za-z0-9_.-]+)([ \t]*=)(.*)$")


def _has_illegal_control(text: str) -> bool:
    return bool(_CONTROL_CHAR_RE.search(text)) or ("\n" in text) or ("\r" in text)


def _has_xml_illegal_char(val: Any) -> bool:
    return isinstance(val, str) and bool(_CONTROL_CHAR_RE.search(val))


def _split_raw_code(raw_code: str) -> list[str]:
    """Split multiline code strictly on CR/LF without splitting on form-feed/vertical-tab."""
    if raw_code == "":
        return []
    lines = _LINE_SPLIT_RE.split(raw_code)
    if raw_code.endswith(("\r\n", "\n", "\r")) and lines and lines[-1] == "":
        lines.pop()
    return lines


def _normalize_lang(raw: Any) -> str:
    if raw is None:
        return ""
    return re.sub(r"[^A-Za-z0-9_+.#-]", "", str(raw).strip().lower())


def _svg_space(text: str, esc_fn: EscFn) -> str:
    """Escape XML and convert spaces to non-breaking spaces so indentation never collapses."""
    return esc_fn(text).replace(" ", "&#160;")


def _find_comment_split(line: str, marker: str, *, single_quote_strings: bool = True) -> tuple[str, str]:
    """Split trailing line comment outside quoted string literals in strict O(N) time."""
    in_str: Optional[str] = None
    i = 0
    n = len(line)
    mlen = len(marker)
    while i < n:
        ch = line[i]
        if in_str:
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == in_str:
                in_str = None
        else:
            if ch == '"' or (single_quote_strings and ch == "'"):
                in_str = ch
            elif line[i : i + mlen] == marker:
                return line[:i], line[i:]
        i += 1
    return line, ""


def _tokenize_generic(
    line: str,
    p: dict[str, str],
    esc_fn: EscFn,
    *,
    keywords: frozenset[str],
    comment_marker: Optional[str] = "#",
    case_insensitive_kw: bool = False,
    single_quote_strings: bool = True,
) -> str:
    """Single-pass O(N) syntax highlighter with zero regex backtracking."""
    code_part, comment = (
        _find_comment_split(line, comment_marker, single_quote_strings=single_quote_strings)
        if comment_marker
        else (line, "")
    )
    out: list[str] = []
    plain: list[str] = []

    def _flush_plain() -> None:
        if plain:
            out.append(f'<tspan fill="{p["muted"]}">{_svg_space("".join(plain), esc_fn)}</tspan>')
            plain.clear()

    i = 0
    n = len(code_part)
    while i < n:
        ch = code_part[i]
        # String literal (double quote always; single quote in Python/JS/TS/SQL, or short char literal in Rust/Go/C).
        if ch == '"' or (single_quote_strings and ch == "'"):
            _flush_plain()
            quote = ch
            j = i + 1
            closed = False
            while j < n:
                cj = code_part[j]
                if cj == "\\" and j + 1 < n:
                    j += 2
                    continue
                if cj == quote:
                    j += 1
                    closed = True
                    break
                j += 1
            color = p["teal"] if closed else p["dim"]
            out.append(f'<tspan fill="{color}">{_svg_space(code_part[i:j], esc_fn)}</tspan>')
            i = j
            continue
        if ch == "'" and not single_quote_strings:
            # Strict char literal ('x' or escaped '\n', '\'', '\x1b') so Rust lifetimes ('a, 'b) never collide.
            char_end: Optional[int] = None
            if i + 2 < n and code_part[i + 1] != "\\" and code_part[i + 1] != "'" and code_part[i + 2] == "'":
                char_end = i + 3
            elif i + 1 < n and code_part[i + 1] == "\\":
                end_limit = min(n, i + 10)
                j = i + 2
                if j < end_limit:
                    j += 1
                while j < end_limit:
                    if code_part[j] == "'":
                        char_end = j + 1
                        break
                    j += 1
            if char_end is not None:
                _flush_plain()
                out.append(f'<tspan fill="{p["teal"]}">{_svg_space(code_part[i:char_end], esc_fn)}</tspan>')
                i = char_end
                continue
            plain.append(ch)
            i += 1
            continue
        if ch.isdigit():
            _flush_plain()
            j = i + 1
            if ch == "0" and j < n and code_part[j] in ("x", "X"):
                j += 1
                while j < n and code_part[j] in "0123456789abcdefABCDEF_":
                    j += 1
            else:
                has_dot = False
                while j < n:
                    cj = code_part[j]
                    if cj.isdigit() or cj == "_":
                        j += 1
                    elif cj == "." and not has_dot and j + 1 < n and code_part[j + 1].isdigit():
                        has_dot = True
                        j += 1
                    else:
                        break
            out.append(f'<tspan fill="{p["amber"]}">{_svg_space(code_part[i:j], esc_fn)}</tspan>')
            i = j
            continue
        if ch.isalpha() or ch == "_":
            _flush_plain()
            j = i + 1
            while j < n and (code_part[j].isalnum() or code_part[j] == "_"):
                j += 1
            tok = code_part[i:j]
            cmp_tok = tok.upper() if case_insensitive_kw else tok
            if cmp_tok in keywords:
                color = p["violet"]
            elif j < n and code_part[j] == "(":
                color = p["cyan"]
            elif tok.isupper() and len(tok) > 1 and not case_insensitive_kw:
                color = p["blue"]
            else:
                color = p["fg"]
            out.append(f'<tspan fill="{color}">{_svg_space(tok, esc_fn)}</tspan>')
            i = j
            continue
        plain.append(ch)
        i += 1

    _flush_plain()
    if comment:
        out.append(f'<tspan fill="{p["dim"]}">{_svg_space(comment, esc_fn)}</tspan>')
    return "".join(out)


def _ends_with_odd_backslashes(s: str) -> bool:
    count = 0
    for ch in reversed(s):
        if ch == "\\":
            count += 1
        else:
            break
    return (count % 2) == 1


def _tokenize_json(line: str, p: dict[str, str], esc_fn: EscFn) -> str:
    out: list[str] = []
    pos = 0
    for m in _JSON_TOKEN_RE.finditer(line):
        if m.start() > pos:
            out.append(f'<tspan fill="{p["dim"]}">{_svg_space(line[pos:m.start()], esc_fn)}</tspan>')
        tok = m.group(0)
        if tok.startswith('"'):
            if tok.endswith(":"):
                key_str = tok[:-1].rstrip()
                tail = tok[len(key_str) :]
                out.append(f'<tspan fill="{p["cyan"]}">{_svg_space(key_str, esc_fn)}</tspan>')
                out.append(f'<tspan fill="{p["dim"]}">{_svg_space(tail, esc_fn)}</tspan>')
            elif len(tok) >= 2 and tok.endswith('"') and not _ends_with_odd_backslashes(tok[:-1]):
                out.append(f'<tspan fill="{p["teal"]}">{_svg_space(tok, esc_fn)}</tspan>')
            else:
                out.append(f'<tspan fill="{p["dim"]}">{_svg_space(tok, esc_fn)}</tspan>')
        elif tok in ("true", "false", "null"):
            out.append(f'<tspan fill="{p["violet"]}">{_svg_space(tok, esc_fn)}</tspan>')
        else:
            out.append(f'<tspan fill="{p["amber"]}">{_svg_space(tok, esc_fn)}</tspan>')
        pos = m.end()
    if pos < len(line):
        out.append(f'<tspan fill="{p["dim"]}">{_svg_space(line[pos:], esc_fn)}</tspan>')
    return "".join(out)


def _tokenize_shell_cmd(cmd: str, p: dict[str, str], esc_fn: EscFn) -> str:
    code_part, comment = _find_comment_split(cmd, "#")
    parts = re.split(r"([ \t]+)", code_part)
    out: list[str] = []
    seen_bin = False
    for part in parts:
        if not part:
            continue
        if part.isspace():
            out.append(f'<tspan fill="{p["fg"]}">{_svg_space(part, esc_fn)}</tspan>')
            continue
        if part in ("&&", "||", "|", ";"):
            out.append(f'<tspan fill="{p["dim"]}">{_svg_space(part, esc_fn)}</tspan>')
            seen_bin = False
            continue
        if not seen_bin:
            out.append(f'<tspan fill="{p["fg"]}" font-weight="600">{_svg_space(part, esc_fn)}</tspan>')
            seen_bin = True
        elif part.startswith("-"):
            out.append(f'<tspan fill="{p["blue"]}">{_svg_space(part, esc_fn)}</tspan>')
        elif part.startswith('"') or part.startswith("'"):
            out.append(f'<tspan fill="{p["teal"]}">{_svg_space(part, esc_fn)}</tspan>')
        elif "/" in part or part.endswith((".json", ".py", ".md", ".svg", ".toml", ".yaml", ".yml", ".sh")):
            out.append(f'<tspan fill="{p["cyan"]}">{_svg_space(part, esc_fn)}</tspan>')
        else:
            out.append(f'<tspan fill="{p["fg"]}">{_svg_space(part, esc_fn)}</tspan>')
    if comment:
        out.append(f'<tspan fill="{p["dim"]}">{_svg_space(comment, esc_fn)}</tspan>')
    return "".join(out)


def _tokenize_kv(line: str, p: dict[str, str], esc_fn: EscFn, key_re: re.Pattern[str]) -> str:
    code_part, comment = _find_comment_split(line, "#")
    stripped = code_part.strip()
    if stripped.startswith("[") and stripped.endswith("]"):
        out = f'<tspan fill="{p["violet"]}" font-weight="600">{_svg_space(code_part, esc_fn)}</tspan>'
        if comment:
            out += f'<tspan fill="{p["dim"]}">{_svg_space(comment, esc_fn)}</tspan>'
        return out
    m = key_re.match(code_part)
    if m:
        indent, key, sep, val = m.groups()
        parts = [
            f'<tspan fill="{p["fg"]}">{_svg_space(indent, esc_fn)}</tspan>' if indent else "",
            f'<tspan fill="{p["cyan"]}">{_svg_space(key, esc_fn)}</tspan>',
            f'<tspan fill="{p["dim"]}">{_svg_space(sep, esc_fn)}</tspan>',
            _tokenize_generic(val, p, esc_fn, keywords=frozenset({"true", "false", "null"}), comment_marker=None)
            if val
            else "",
        ]
        if comment:
            parts.append(f'<tspan fill="{p["dim"]}">{_svg_space(comment, esc_fn)}</tspan>')
        return "".join(parts)
    return _tokenize_generic(line, p, esc_fn, keywords=frozenset({"true", "false", "null"}), comment_marker="#")


def _tokenize_line(line: str, lang: str, p: dict[str, str], esc_fn: EscFn, *, dimmed: bool = False) -> str:
    if not line:
        return ""
    if dimmed:
        return f'<tspan fill="{p["muted"]}">{_svg_space(line, esc_fn)}</tspan>'
    lg = _normalize_lang(lang)
    if lg in ("py", "python"):
        return _tokenize_generic(line, p, esc_fn, keywords=_PY_KEYWORDS, comment_marker="#")
    if lg in ("json", "jsonc"):
        return _tokenize_json(line, p, esc_fn)
    if lg in ("sh", "bash", "shell", "zsh"):
        return _tokenize_shell_cmd(line, p, esc_fn)
    if lg in ("js", "javascript", "ts", "typescript"):
        return _tokenize_generic(line, p, esc_fn, keywords=_GO_RUST_JS_KEYWORDS, comment_marker="//")
    if lg in ("go", "golang", "rs", "rust", "c", "cpp", "java"):
        return _tokenize_generic(
            line, p, esc_fn, keywords=_GO_RUST_JS_KEYWORDS, comment_marker="//", single_quote_strings=False
        )
    if lg in ("yaml", "yml"):
        return _tokenize_kv(line, p, esc_fn, _YAML_KEY_RE)
    if lg == "toml":
        return _tokenize_kv(line, p, esc_fn, _TOML_KEY_RE)
    if lg == "sql":
        return _tokenize_generic(line, p, esc_fn, keywords=_SQL_KEYWORDS, comment_marker="--", case_insensitive_kw=True)
    return f'<tspan fill="{p["fg"]}">{_svg_space(line, esc_fn)}</tspan>'


def _normalize_listing_lines(raw_lines: Any, raw_code: Any = None) -> Optional[list[dict[str, Any]]]:
    if raw_lines is None and isinstance(raw_code, str):
        raw_lines = _split_raw_code(raw_code)
    if not isinstance(raw_lines, list):
        return None
    out: list[dict[str, Any]] = []
    for item in raw_lines:
        if isinstance(item, str):
            text = item.replace("\t", "    ")
            if _has_illegal_control(text):
                return None
            out.append({"text": text, "highlight": False, "accent": None, "dim": False, "note": ""})
        elif isinstance(item, dict):
            if "text" not in item or not isinstance(item.get("text"), str):
                return None
            text = item["text"].replace("\t", "    ")
            if _has_illegal_control(text):
                return None
            raw_note = item.get("note")
            if _has_xml_illegal_char(raw_note):
                return None
            note = _flatten_single_line(raw_note)
            out.append(
                {
                    "text": text,
                    "highlight": bool(item.get("highlight", False)),
                    "accent": item.get("accent"),
                    "dim": bool(item.get("dim", False)),
                    "note": note,
                }
            )
        else:
            return None
    return out


def _normalize_terminal_entries(raw_entries: Any) -> Optional[list[dict[str, Any]]]:
    if not isinstance(raw_entries, list):
        return None
    out: list[dict[str, Any]] = []
    for item in raw_entries:
        if isinstance(item, str):
            text = item.replace("\t", "    ")
            if _has_illegal_control(text):
                return None
            out.append(
                {
                    "kind": "out",
                    "text": text,
                    "prompt": "$",
                    "note": "",
                    "marker": "",
                    "accent": None,
                    "right": "",
                }
            )
        elif isinstance(item, dict):
            kind = str(item.get("kind") or "").strip().lower()
            if kind not in TERMINAL_KINDS:
                return None
            if kind == "sep":
                out.append({"kind": "sep", "text": "", "prompt": "", "note": "", "marker": "", "accent": None, "right": ""})
                continue
            if "text" not in item or not isinstance(item.get("text"), str):
                return None
            text = item["text"].replace("\t", "    ")
            if _has_illegal_control(text):
                return None
            for aux_key in ("prompt", "note", "marker", "right"):
                if _has_xml_illegal_char(item.get(aux_key)):
                    return None
            prompt = _flatten_single_line(item.get("prompt")) or "$"
            out.append(
                {
                    "kind": kind,
                    "text": text,
                    "prompt": prompt,
                    "note": _flatten_single_line(item.get("note")),
                    "marker": _flatten_single_line(item.get("marker")),
                    "accent": item.get("accent"),
                    "right": _flatten_single_line(item.get("right")),
                }
            )
        else:
            return None
    return out


def _normalize_diff_lines(raw_lines: Any, raw_code: Any = None) -> Optional[list[dict[str, Any]]]:
    if raw_lines is None and isinstance(raw_code, str):
        raw_lines = _split_raw_code(raw_code)
    if not isinstance(raw_lines, list):
        return None
    out: list[dict[str, Any]] = []
    for item in raw_lines:
        if isinstance(item, str):
            raw_s = item.replace("\t", "    ")
            if _has_illegal_control(raw_s):
                return None
            if raw_s.startswith("+"):
                op, text = "+", raw_s[1:]
            elif raw_s.startswith("-"):
                op, text = "-", raw_s[1:]
            elif raw_s.startswith(" "):
                op, text = " ", raw_s[1:]
            else:
                op, text = " ", raw_s
            out.append({"op": op, "text": text, "note": ""})
        elif isinstance(item, dict):
            raw_op = item.get("op", " ")
            if not isinstance(raw_op, str) or raw_op not in DIFF_OPS:
                return None
            if "text" not in item or not isinstance(item.get("text"), str):
                return None
            text = item["text"].replace("\t", "    ")
            if _has_illegal_control(text):
                return None
            if _has_xml_illegal_char(item.get("note")):
                return None
            out.append({"op": raw_op, "text": text, "note": _flatten_single_line(item.get("note"))})
        else:
            return None
    return out


def _normalize_pane(raw: Any) -> Optional[dict[str, Any]]:
    if not isinstance(raw, dict):
        return None
    if _has_xml_illegal_char(raw.get("label")):
        return None
    label = _flatten_single_line(raw.get("label"))
    if not label:
        return None
    lines = _normalize_listing_lines(raw.get("lines"), raw.get("code"))
    if lines is None:
        return None
    return {
        "label": label,
        "lang": _normalize_lang(raw.get("lang")),
        "accent": raw.get("accent"),
        "lines": lines,
    }


def _compute_listing_geometry(
    lines: list[dict[str, Any]],
    *,
    show_line_numbers: bool,
    start_line: int,
    measure_fn: MeasureFn,
) -> tuple[int, int, Optional[float], float, float]:
    """Return (num_x, code_x, note_x_or_none, max_code_w, max_note_w)."""
    max_ln = start_line + max(0, len(lines) - 1)
    num_digits = len(str(max_ln))
    num_x = max(26, 8 + num_digits * 8)
    code_x = (num_x + 18) if show_line_numbers else 10
    max_code_w = max((measure_fn(ln["text"], 12.5, family="mono") for ln in lines if ln["text"]), default=0.0)
    notes = [ln["note"] for ln in lines if ln["note"]]
    if not notes:
        return num_x, code_x, None, max_code_w, 0.0
    max_note_w = max(measure_fn(n, 11.5, family="sans") for n in notes)
    min_note_x = code_x + max_code_w + 28.0
    max_note_x = CODE_WIDTH - max_note_w - 4.0
    note_x = min(max(560.0, min_note_x), max_note_x) if min_note_x <= max_note_x + 1e-6 else min_note_x
    return num_x, code_x, note_x, max_code_w, max_note_w


def _compute_diff_gutter(
    rows: list[dict[str, Any]],
    *,
    show_line_numbers: bool,
    old_start: int,
    new_start: int,
) -> tuple[int, int, int, int]:
    """Return (old_x, new_x, sign_x, code_x)."""
    if not show_line_numbers:
        return 0, 0, 12, 30
    old_count = sum(1 for r in rows if r["op"] in ("-", " "))
    new_count = sum(1 for r in rows if r["op"] in ("+", " "))
    old_max = old_start + max(0, old_count - 1)
    new_max = new_start + max(0, new_count - 1)
    old_x = max(26, 8 + len(str(old_max)) * 8)
    new_x = old_x + max(26, 8 + len(str(new_max)) * 8)
    sign_x = new_x + 16
    code_x = sign_x + 18
    return old_x, new_x, sign_x, code_x


def _terminal_out_x(marker: str, measure_fn: MeasureFn) -> int:
    if not marker:
        return 30
    return max(30, 14 + round(measure_fn(marker, 12, family="mono", bold=True)) + 8)


def _listing_default_meta(lang: str, count: int) -> str:
    unit = "line" if count == 1 else "lines"
    return f"{lang} · {count} {unit}" if lang else f"{count} {unit}"


def derive_code_alt(code: dict[str, Any]) -> str:
    raw_alt = code.get("alt")
    if isinstance(raw_alt, str):
        clean_alt = _flatten_single_line(raw_alt)
        if clean_alt:
            return clean_alt
    caption = _flatten_single_line(code.get("caption"))
    if caption:
        return caption
    title = _flatten_single_line(code.get("title"))
    lang = _normalize_lang(code.get("lang"))
    if title and lang:
        return f"{title} ({lang})"
    if title:
        return title
    left = code.get("left")
    right = code.get("right")
    if isinstance(left, dict) and isinstance(right, dict):
        l_lbl = _flatten_single_line(left.get("label"))
        r_lbl = _flatten_single_line(right.get("label"))
        if l_lbl and r_lbl:
            return f"{l_lbl} vs {r_lbl}"
    return f"Code ({lang})" if lang else "Code block"


def collect_code_urls(code: dict[str, Any], prefix: str = "code") -> list[tuple[str, str]]:
    urls: list[tuple[str, str]] = []
    if isinstance(code.get("url"), str) and code["url"].strip():
        urls.append((f"{prefix}.url", code["url"].strip()))
    return urls


def _check_positive_int(val: Any, name: str, errors: list[str], default: int = 1) -> int:
    if val is None:
        return default
    if isinstance(val, bool) or not isinstance(val, int) or val < 1:
        errors.append(f"{name} must be an integer >= 1")
        return default
    return val


def _check_optional_bool(val: Any, name: str, errors: list[str], default: bool) -> bool:
    if val is None:
        return default
    if not isinstance(val, bool):
        errors.append(f"{name} must be a boolean")
        return default
    return val


def _check_optional_color(val: Any, name: str, errors: list[str]) -> None:
    if val is None or val == "":
        return
    if not isinstance(val, str):
        errors.append(f"{name} must be a color token string")
        return
    if val not in _VALID_COLOR_NAMES and not re.fullmatch(r"#[0-9a-fA-F]{6}", val):
        errors.append(f"{name} uses unknown color token {val!r}")


def _check_no_xml_illegal(val: Any, name: str, errors: list[str]) -> None:
    if _has_xml_illegal_char(val):
        errors.append(f"{name} contains XML-illegal control characters")


def validate_code_layout(
    code: dict[str, Any],
    *,
    measure_fn: MeasureFn,
    safe_url_fn: SafeUrlFn,
    prefix: str = "code",
) -> list[str]:
    errors: list[str] = []
    if not isinstance(code, dict):
        return [f"{prefix} must be an object"]

    try:
        variant = resolve_variant("code", code)
    except ValueError as exc:
        msg = str(exc)
        if msg.startswith("code."):
            msg = msg[len("code.") :]
        return [f"{prefix}.{msg}"]

    if "url" in code and code["url"] is not None:
        if not isinstance(code["url"], str) or not safe_url_fn(code["url"]):
            errors.append(f"{prefix}.url uses disallowed or invalid URL scheme: {code['url']!r}")
    if "alt" in code and code["alt"] is not None and not isinstance(code["alt"], str):
        errors.append(f"{prefix}.alt must be a string")
    _check_optional_bool(code.get("copy_fallback"), f"{prefix}.copy_fallback", errors, False)
    show_nums = _check_optional_bool(code.get("line_numbers"), f"{prefix}.line_numbers", errors, True)
    _check_optional_color(code.get("accent"), f"{prefix}.accent", errors)
    _check_optional_color(code.get("status_accent"), f"{prefix}.status_accent", errors)
    for text_field in ("title", "meta", "caption", "hunk", "status", "alt"):
        _check_no_xml_illegal(code.get(text_field), f"{prefix}.{text_field}", errors)

    caption = _flatten_single_line(code.get("caption"))
    if variant != "native" and caption:
        cap_w = measure_fn(caption, 10, family="mono", letter_spacing=0.4)
        cap_pad = 14 if variant == "terminal" else 0
        if cap_pad + cap_w > CODE_WIDTH - 4:
            errors.append(f"{prefix}.caption overflows ({cap_w:.0f}px > {CODE_WIDTH - 4 - cap_pad}px): {caption!r}")

    if variant == "terminal" or (variant == "native" and code.get("entries") is not None):
        entries = _normalize_terminal_entries(code.get("entries"))
        if entries is None or len(entries) < 1 or len(entries) > 30:
            errors.append(f"{prefix}.entries must be a list of 1 to 30 valid terminal entries")
            return errors
        if not any(e["kind"] != "sep" for e in entries):
            errors.append(f"{prefix}.entries requires at least one 'cmd' or 'out' entry")
            return errors
        if variant == "native":
            return errors

        title = _flatten_single_line(code.get("title")) or _normalize_lang(code.get("lang")) or "shell"
        status = _flatten_single_line(code.get("status"))
        title_w = measure_fn(title.upper(), 10.5, family="mono", bold=True, letter_spacing=0.8)
        if status:
            pill_w = max(72, round(measure_fn(status, 10, family="mono", bold=True) + 24))
            if 28 + title_w + 16 > CODE_WIDTH - 12 - pill_w:
                errors.append(f"{prefix}.title collides with status pill ({title!r} vs {status!r})")
        elif 28 + title_w > CODE_WIDTH - 14:
            errors.append(f"{prefix}.title overflows header ({title_w:.0f}px > {CODE_WIDTH - 42}px)")

        for ei, entry in enumerate(entries):
            if entry["kind"] == "sep":
                continue
            _check_optional_color(entry["accent"], f"{prefix}.entries[{ei}].accent", errors)
            if entry["kind"] == "cmd":
                if len(entry["prompt"]) > 4:
                    errors.append(f"{prefix}.entries[{ei}].prompt too wide (max 4 chars): {entry['prompt']!r}")
                cmd_x = max(30, 14 + round(measure_fn(entry["prompt"], 12.5, family="mono", bold=True)) + 8)
                cmd_w = measure_fn(entry["text"], 12.5, family="mono")
                note_w = measure_fn(entry["note"], 11.5, family="sans") if entry["note"] else 0.0
                avail = (CODE_WIDTH - 14 - note_w - 16) if note_w else (CODE_WIDTH - 14)
                if cmd_x + cmd_w > avail + 1e-6:
                    errors.append(
                        f"{prefix}.entries[{ei}].text overflows ({cmd_x + cmd_w:.0f}px > {avail:.0f}px)"
                    )
            else:
                if len(entry["marker"]) > 2:
                    errors.append(f"{prefix}.entries[{ei}].marker too wide (max 2 chars): {entry['marker']!r}")
                out_x = _terminal_out_x(entry["marker"], measure_fn)
                out_w = measure_fn(entry["text"], 12, family="mono")
                right_w = measure_fn(entry["right"], 11, family="mono") if entry["right"] else 0.0
                avail = (CODE_WIDTH - 14 - right_w - 16) if right_w else (CODE_WIDTH - 14)
                if out_x + out_w > avail + 1e-6:
                    errors.append(
                        f"{prefix}.entries[{ei}].text overflows ({out_x + out_w:.0f}px > {avail:.0f}px)"
                    )
        return errors

    if variant == "split" or (variant == "native" and (code.get("left") is not None or code.get("right") is not None)):
        left = _normalize_pane(code.get("left"))
        right = _normalize_pane(code.get("right"))
        if left is None:
            errors.append(f"{prefix}.left must be an object with non-empty 'label' and valid 'lines' or 'code'")
        if right is None:
            errors.append(f"{prefix}.right must be an object with non-empty 'label' and valid 'lines' or 'code'")
        if left is None or right is None:
            return errors
        if len(left["lines"]) < 1 or len(left["lines"]) > 25:
            errors.append(f"{prefix}.left.lines must have 1 to 25 lines")
        if len(right["lines"]) < 1 or len(right["lines"]) > 25:
            errors.append(f"{prefix}.right.lines must have 1 to 25 lines")
        if variant == "native":
            return errors

        mid = 400
        rx0 = 420
        if measure_fn(left["label"].upper(), 10, family="mono", bold=True, letter_spacing=1.0) > mid - 4:
            errors.append(f"{prefix}.left.label overflows left pane ({left['label']!r})")
        if measure_fn(right["label"].upper(), 10, family="mono", bold=True, letter_spacing=1.0) > (CODE_WIDTH - rx0 - 4):
            errors.append(f"{prefix}.right.label overflows right pane ({right['label']!r})")
        _check_optional_color(left.get("accent"), f"{prefix}.left.accent", errors)
        _check_optional_color(right.get("accent"), f"{prefix}.right.accent", errors)
        for li, ln in enumerate(left["lines"]):
            _check_optional_color(ln["accent"], f"{prefix}.left.lines[{li}].accent", errors)
            lw = measure_fn(ln["text"], 12, family="mono")
            if 10 + lw > mid - 6 + 1e-6:
                errors.append(f"{prefix}.left.lines[{li}] overflows left pane ({10 + lw:.0f}px > {mid - 6}px)")
        for ri, ln in enumerate(right["lines"]):
            _check_optional_color(ln["accent"], f"{prefix}.right.lines[{ri}].accent", errors)
            rw = measure_fn(ln["text"], 12, family="mono")
            if 10 + rw > (CODE_WIDTH - rx0 - 6) + 1e-6:
                errors.append(
                    f"{prefix}.right.lines[{ri}] overflows right pane ({10 + rw:.0f}px > {CODE_WIDTH - rx0 - 6}px)"
                )
        return errors

    if variant == "diff" or (
        variant == "native"
        and (
            _normalize_lang(code.get("lang")) == "diff"
            or (isinstance(code.get("lines"), list) and any(isinstance(x, dict) and "op" in x for x in code["lines"]))
        )
    ):
        old_start = _check_positive_int(code.get("old_start"), f"{prefix}.old_start", errors, 1)
        new_start = _check_positive_int(code.get("new_start"), f"{prefix}.new_start", errors, 1)
        rows = _normalize_diff_lines(code.get("lines"), code.get("code"))
        if rows is None or len(rows) < 1 or len(rows) > 30:
            errors.append(f"{prefix}.lines must have 1 to 30 valid diff lines")
            return errors
        if variant == "native":
            return errors

        _, _, _, code_x = _compute_diff_gutter(rows, show_line_numbers=show_nums, old_start=old_start, new_start=new_start)
        adds = sum(1 for r in rows if r["op"] == "+")
        dels = sum(1 for r in rows if r["op"] == "-")
        title = _flatten_single_line(code.get("title")) or "diff"
        hunk = _flatten_single_line(code.get("hunk"))
        title_w = measure_fn(title, 11, family="mono", bold=True)
        hunk_w = (16 + measure_fn(hunk, 10.5, family="mono")) if hunk else 0.0
        delta_w = (
            measure_fn(f"+{adds}", 11, family="mono", bold=True)
            + 10
            + measure_fn(f"-{dels}", 11, family="mono", bold=True)
        )
        if title_w + hunk_w + 16 > CODE_WIDTH - delta_w:
            errors.append(f"{prefix}.title/hunk collides with +{adds}/-{dels} delta summary")
        for ri, row in enumerate(rows):
            cw = measure_fn(row["text"], 12.5, family="mono")
            nw = measure_fn(row["note"], 11.5, family="sans") if row["note"] else 0.0
            avail = (CODE_WIDTH - 10 - nw - 16) if nw else (CODE_WIDTH - 8)
            if code_x + cw > avail + 1e-6:
                errors.append(f"{prefix}.lines[{ri}] overflows ({code_x + cw:.0f}px > {avail:.0f}px)")
        return errors

    # Default: listing (or native plain code)
    start_line = _check_positive_int(code.get("start_line"), f"{prefix}.start_line", errors, 1)
    lines = _normalize_listing_lines(code.get("lines"), code.get("code"))
    if lines is None or len(lines) < 1 or len(lines) > 30:
        errors.append(f"{prefix}.lines (or code) must have 1 to 30 valid lines")
        return errors
    if variant == "native":
        return errors

    _, code_x, note_x, max_code_w, max_note_w = _compute_listing_geometry(
        lines, show_line_numbers=show_nums, start_line=start_line, measure_fn=measure_fn
    )
    title = _flatten_single_line(code.get("title"))
    lang = _normalize_lang(code.get("lang"))
    meta = _flatten_single_line(code.get("meta")) or _listing_default_meta(lang, len(lines))
    tw = measure_fn(title, 11, family="mono", bold=True) if title else 0.0
    mw = measure_fn(meta.upper(), 10, family="mono", bold=True, letter_spacing=1.0) if meta else 0.0
    if tw and mw and tw + 20 + mw > CODE_WIDTH:
        errors.append(f"{prefix}.title collides with meta ({title!r} vs {meta!r})")
    if tw > CODE_WIDTH - 4:
        errors.append(f"{prefix}.title overflows ({tw:.0f}px > {CODE_WIDTH - 4}px)")
    if mw > CODE_WIDTH - 4:
        errors.append(f"{prefix}.meta overflows ({mw:.0f}px > {CODE_WIDTH - 4}px)")

    for li, ln in enumerate(lines):
        _check_optional_color(ln["accent"], f"{prefix}.lines[{li}].accent", errors)
    if note_x is not None:
        if code_x + max_code_w + 28.0 > CODE_WIDTH - max_note_w - 4.0 + 1e-6:
            errors.append(
                f"{prefix} code + margin notes overflow {CODE_WIDTH}px "
                f"(code={code_x + max_code_w:.0f}px, notes={max_note_w:.0f}px)"
            )
    else:
        for li, ln in enumerate(lines):
            cw = measure_fn(ln["text"], 12.5, family="mono")
            if code_x + cw > CODE_WIDTH - 6 + 1e-6:
                errors.append(f"{prefix}.lines[{li}] overflows ({code_x + cw:.0f}px > {CODE_WIDTH - 6}px)")
    return errors


def _fenced_block(text: str, lang: str = "") -> str:
    """Wrap code text in a CommonMark §4.5 backtick fence longer than any embedded backtick run."""
    runs = [len(m.group(0)) for m in re.finditer(r"`+", text)]
    fence = "`" * max(3, max(runs, default=0) + 1)
    safe_lang = _normalize_lang(lang)
    return f"{fence}{safe_lang}\n{text}\n{fence}"


def render_code_native(code: dict[str, Any], *, commands_only: bool = False) -> str:
    """Render any code component spec as idiomatic GitHub-Flavored Markdown."""
    if not isinstance(code, dict):
        raise ValueError("code must be an object")

    variant = resolve_variant("code", code)
    caption = _escape_sub_text(code.get("caption"))
    url = code.get("url")
    footer = f"\n\n<sub>{_md_link(caption, url)}</sub>" if caption and not commands_only else ""

    if variant == "native":
        if code.get("entries") is not None:
            shape = "terminal"
        elif code.get("left") is not None or code.get("right") is not None:
            shape = "split"
        elif _normalize_lang(code.get("lang")) == "diff" or (
            isinstance(code.get("lines"), list) and any(isinstance(x, dict) and "op" in x for x in code["lines"])
        ):
            shape = "diff"
        else:
            shape = "listing"
    else:
        shape = variant

    if shape == "terminal":
        entries = _normalize_terminal_entries(code.get("entries"))
        if entries is None or not any(e["kind"] != "sep" for e in entries):
            raise ValueError("code.entries requires 1 to 30 valid terminal entries")
        lang = _normalize_lang(code.get("lang")) or "bash"
        if commands_only:
            cmds = [e["text"] for e in entries if e["kind"] == "cmd" and e["text"]]
            if not cmds:
                cmds = [e["text"] for e in entries if e["kind"] != "sep"]
            return _fenced_block("\n".join(cmds), lang)
        has_out = any(e["kind"] == "out" for e in entries)
        body_lines: list[str] = []
        for entry in entries:
            if entry["kind"] == "sep":
                body_lines.append("")
            elif entry["kind"] == "cmd":
                body_lines.append(f"{entry['prompt']} {entry['text']}" if has_out else entry["text"])
            else:
                prefix = f"{entry['marker']} " if entry["marker"] else ""
                body_lines.append(f"{prefix}{entry['text']}")
        return _fenced_block("\n".join(body_lines), lang) + footer

    if shape == "split":
        left = _normalize_pane(code.get("left"))
        right = _normalize_pane(code.get("right"))
        if left is None or right is None or not left["lines"] or not right["lines"]:
            raise ValueError("code split requires valid 'left' and 'right' panes with 1 to 25 lines")
        left_label = _escape_sub_text(left["label"])
        right_label = _escape_sub_text(right["label"])
        left_block = f"**{left_label}**\n\n" + _fenced_block(
            "\n".join(ln["text"] for ln in left["lines"]), left["lang"]
        )
        right_block = f"**{right_label}**\n\n" + _fenced_block(
            "\n".join(ln["text"] for ln in right["lines"]), right["lang"]
        )
        return f"{left_block}\n\n{right_block}{footer}"

    if shape == "diff":
        rows = _normalize_diff_lines(code.get("lines"), code.get("code"))
        if rows is None or not rows:
            raise ValueError("code diff requires 1 to 30 valid lines")
        diff_text = "\n".join(f"{r['op']}{r['text']}" for r in rows)
        return _fenced_block(diff_text, "diff") + footer

    lines = _normalize_listing_lines(code.get("lines"), code.get("code"))
    if lines is None or not lines:
        raise ValueError("code requires 1 to 30 valid lines")
    lang = _normalize_lang(code.get("lang"))
    return _fenced_block("\n".join(ln["text"] for ln in lines), lang) + footer


def render_code_svg(
    code: dict[str, Any],
    p: dict[str, str],
    *,
    sans: str,
    mono: str,
    measure_fn: MeasureFn,
    color_fn: ColorFn,
    esc_fn: EscFn,
) -> str:
    """Render a transparent Markdown-outwards SVG code block (listing, terminal, diff, or split)."""
    if not isinstance(code, dict):
        raise ValueError("code must be an object")
    variant = resolve_variant("code", code)
    if variant not in ("listing", "terminal", "diff", "split"):
        raise ValueError(f"render_code_svg supports listing, terminal, diff, or split, got {variant!r}")

    for text_field in ("title", "meta", "caption", "hunk", "status"):
        if _has_xml_illegal_char(code.get(text_field)):
            raise ValueError(f"code.{text_field} contains XML-illegal control characters")

    raw_line_nums = code.get("line_numbers")
    if raw_line_nums is not None and not isinstance(raw_line_nums, bool):
        raise ValueError("code.line_numbers must be a boolean")
    show_nums = True if raw_line_nums is None else raw_line_nums

    caption = _flatten_single_line(code.get("caption"))
    parts: list[str] = []

    if variant == "terminal":
        entries = _normalize_terminal_entries(code.get("entries"))
        if entries is None or len(entries) < 1 or len(entries) > 30 or not any(e["kind"] != "sep" for e in entries):
            raise ValueError("terminal code block requires 1 to 30 valid entries")

        title = _flatten_single_line(code.get("title")) or _normalize_lang(code.get("lang")) or "shell"
        status = _flatten_single_line(code.get("status"))
        prompt_accent = color_fn(p, code.get("accent"), "cyan")

        parts.append(
            f'  <rect x="0.5" y="0.5" width="{CODE_WIDTH - 1}" height="34" rx="6" '
            f'fill="{p["subcard"]}" stroke="{p["border"]}"/>'
        )
        parts.append(
            f'  <text x="14" y="21" fill="{prompt_accent}" font-family="{mono}" font-size="11" font-weight="700">$</text>'
        )
        parts.append(
            f'  <text x="28" y="21" fill="{p["muted"]}" font-family="{mono}" font-size="10.5" '
            f'font-weight="600" letter-spacing="0.8">{esc_fn(title.upper())}</text>'
        )
        if status:
            pill_fill = color_fn(p, code.get("status_accent"), "teal")
            pw = max(72, round(measure_fn(status, 10, family="mono", bold=True) + 24))
            px = CODE_WIDTH - 12 - pw
            parts.append(
                f'  <rect x="{px + 0.5}" y="6.5" width="{pw - 1}" height="21" rx="10.5" '
                f'fill="{p["card"]}" stroke="{p["border"]}"/>'
            )
            parts.append(
                f'  <text x="{px + pw / 2.0:.1f}" y="20.5" text-anchor="middle" fill="{pill_fill}" '
                f'font-family="{mono}" font-size="10" font-weight="600">{esc_fn(status)}</text>'
            )

        y_cur = 46
        for entry in entries:
            kind = entry["kind"]
            if kind == "sep":
                parts.append(
                    f'  <line x1="14" y1="{y_cur + 4.5}" x2="{CODE_WIDTH - 14}" y2="{y_cur + 4.5}" '
                    f'stroke="{p["border"]}" stroke-opacity="0.55" stroke-width="1"/>'
                )
                y_cur += 14
                continue
            y_txt = y_cur + 15
            if kind == "cmd":
                prompt = entry["prompt"]
                cmd_x = max(30, 14 + round(measure_fn(prompt, 12.5, family="mono", bold=True)) + 8)
                parts.append(
                    f'  <text x="14" y="{y_txt}" fill="{prompt_accent}" font-family="{mono}" '
                    f'font-size="12.5" font-weight="700">{esc_fn(prompt)}</text>'
                )
                parts.append(
                    f'  <text x="{cmd_x}" y="{y_txt}" font-family="{mono}" font-size="12.5" xml:space="preserve">'
                    f'{_tokenize_shell_cmd(entry["text"], p, esc_fn)}</text>'
                )
                if entry["note"]:
                    parts.append(
                        f'  <text x="{CODE_WIDTH - 14}" y="{y_txt}" text-anchor="end" fill="{p["dim"]}" '
                        f'font-family="{sans}" font-size="11.5" font-style="italic">{esc_fn(entry["note"])}</text>'
                    )
                y_cur += 24
            else:
                accent = entry["accent"]
                out_x = _terminal_out_x(entry["marker"], measure_fn)
                if entry["marker"]:
                    m_color = color_fn(p, accent, "teal")
                    parts.append(
                        f'  <text x="14" y="{y_txt}" fill="{m_color}" font-family="{mono}" '
                        f'font-size="12" font-weight="700">{esc_fn(entry["marker"])}</text>'
                    )
                fill = color_fn(p, accent, "muted") if accent else p["muted"]
                parts.append(
                    f'  <text x="{out_x}" y="{y_txt}" fill="{fill}" font-family="{mono}" font-size="12" '
                    f'xml:space="preserve">{_svg_space(entry["text"], esc_fn)}</text>'
                )
                if entry["right"]:
                    parts.append(
                        f'  <text x="{CODE_WIDTH - 14}" y="{y_txt}" text-anchor="end" fill="{p["dim"]}" '
                        f'font-family="{mono}" font-size="11">{esc_fn(entry["right"])}</text>'
                    )
                y_cur += 20

        y_bot = y_cur + 8
        parts.append(
            f'  <line x1="0" y1="{y_bot + 0.5}" x2="{CODE_WIDTH}" y2="{y_bot + 0.5}" stroke="{p["border"]}" stroke-width="1"/>'
        )
        if caption:
            parts.append(
                f'  <text x="14" y="{y_bot + 22}" fill="{p["dim"]}" font-family="{mono}" '
                f'font-size="10" letter-spacing="0.4">{esc_fn(caption)}</text>'
            )
            total_h = y_bot + 32
        else:
            total_h = y_bot + 4
        inner = "\n".join(parts)
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{CODE_WIDTH}" height="{total_h}" '
            f'viewBox="0 0 {CODE_WIDTH} {total_h}" fill="none">\n{inner}\n</svg>\n'
        )

    if variant == "split":
        left = _normalize_pane(code.get("left"))
        right = _normalize_pane(code.get("right"))
        if (
            left is None
            or right is None
            or len(left["lines"]) < 1
            or len(left["lines"]) > 25
            or len(right["lines"]) < 1
            or len(right["lines"]) > 25
        ):
            raise ValueError("split code block requires valid 'left' and 'right' panes with 1 to 25 lines")

        mid = 400
        rx0 = 420
        top_accent = color_fn(p, code.get("accent"), "cyan")
        has_left_accent = bool(left.get("accent"))
        left_label_fill = color_fn(p, left.get("accent"), "dim")
        left_rule_stroke = left_label_fill if has_left_accent else p["border"]
        left_rule_op = ' stroke-opacity="0.55"' if has_left_accent else ""
        right_accent = color_fn(p, right.get("accent"), "cyan")

        parts.append(
            f'  <line x1="0" y1="0.75" x2="{CODE_WIDTH}" y2="0.75" '
            f'stroke="{p["fg"]}" stroke-opacity="0.72" stroke-width="1.5"/>'
        )
        parts.append(f'  <rect x="0" y="0" width="32" height="2" fill="{top_accent}"/>')
        parts.append(
            f'  <text x="0" y="23" fill="{left_label_fill}" font-family="{mono}" font-size="10" '
            f'font-weight="600" letter-spacing="1.0">{esc_fn(left["label"].upper())}</text>'
        )
        parts.append(
            f'  <line x1="0" y1="31.5" x2="{mid}" y2="31.5" stroke="{left_rule_stroke}"{left_rule_op} stroke-width="1"/>'
        )
        parts.append(
            f'  <text x="{rx0}" y="23" fill="{right_accent}" font-family="{mono}" font-size="10" '
            f'font-weight="600" letter-spacing="1.0">{esc_fn(right["label"].upper())}</text>'
        )
        parts.append(
            f'  <line x1="{rx0}" y1="31.5" x2="{CODE_WIDTH}" y2="31.5" '
            f'stroke="{right_accent}" stroke-opacity="0.55" stroke-width="1"/>'
        )

        n_rows = max(len(left["lines"]), len(right["lines"]))
        y_cur = 42
        row_h = 22
        for i in range(n_rows):
            y0 = y_cur + i * row_h
            y_txt = y0 + 15
            if i < len(left["lines"]):
                ll = left["lines"][i]
                if ll["highlight"]:
                    ac = color_fn(p, ll["accent"], "cyan")
                    parts.append(f'  <rect x="0" y="{y0}" width="{mid}" height="{row_h}" fill="{ac}" fill-opacity="0.08"/>')
                    parts.append(f'  <rect x="0" y="{y0}" width="2" height="{row_h}" fill="{ac}"/>')
                if ll["text"]:
                    tspans = _tokenize_line(ll["text"], left["lang"], p, esc_fn, dimmed=ll["dim"])
                    parts.append(
                        f'  <text x="10" y="{y_txt}" font-family="{mono}" font-size="12" xml:space="preserve">{tspans}</text>'
                    )
            if i < len(right["lines"]):
                rl = right["lines"][i]
                if rl["highlight"]:
                    ac = color_fn(p, rl["accent"], "teal")
                    parts.append(
                        f'  <rect x="{rx0}" y="{y0}" width="{CODE_WIDTH - rx0}" height="{row_h}" '
                        f'fill="{ac}" fill-opacity="0.08"/>'
                    )
                    parts.append(f'  <rect x="{rx0}" y="{y0}" width="2" height="{row_h}" fill="{ac}"/>')
                if rl["text"]:
                    tspans = _tokenize_line(rl["text"], right["lang"], p, esc_fn, dimmed=rl["dim"])
                    parts.append(
                        f'  <text x="{rx0 + 10}" y="{y_txt}" font-family="{mono}" font-size="12" '
                        f'xml:space="preserve">{tspans}</text>'
                    )

        y_bot = y_cur + n_rows * row_h + 10
        parts.append(
            f'  <line x1="0" y1="{y_bot + 0.75}" x2="{CODE_WIDTH}" y2="{y_bot + 0.75}" '
            f'stroke="{p["fg"]}" stroke-opacity="0.72" stroke-width="1.5"/>'
        )
        if caption:
            parts.append(
                f'  <text x="0" y="{y_bot + 22}" fill="{p["dim"]}" font-family="{mono}" '
                f'font-size="10" letter-spacing="0.4">{esc_fn(caption)}</text>'
            )
            total_h = y_bot + 32
        else:
            total_h = y_bot + 4
        inner = "\n".join(parts)
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{CODE_WIDTH}" height="{total_h}" '
            f'viewBox="0 0 {CODE_WIDTH} {total_h}" fill="none">\n{inner}\n</svg>\n'
        )

    if variant == "diff":
        rows = _normalize_diff_lines(code.get("lines"), code.get("code"))
        if rows is None or len(rows) < 1 or len(rows) > 30:
            raise ValueError("diff code block requires 1 to 30 valid lines")
        old_start = 1 if code.get("old_start") is None else code.get("old_start")
        new_start = 1 if code.get("new_start") is None else code.get("new_start")
        if isinstance(old_start, bool) or not isinstance(old_start, int) or old_start < 1:
            raise ValueError("diff old_start must be an integer >= 1")
        if isinstance(new_start, bool) or not isinstance(new_start, int) or new_start < 1:
            raise ValueError("diff new_start must be an integer >= 1")

        adds = sum(1 for r in rows if r["op"] == "+")
        dels = sum(1 for r in rows if r["op"] == "-")
        title = _flatten_single_line(code.get("title")) or "diff"
        hunk = _flatten_single_line(code.get("hunk"))
        lang = _normalize_lang(code.get("lang"))
        old_x, new_x, sign_x, code_x = _compute_diff_gutter(
            rows, show_line_numbers=show_nums, old_start=old_start, new_start=new_start
        )
        top_accent = color_fn(p, code.get("accent"), "teal")

        parts.append(
            f'  <line x1="0" y1="0.75" x2="{CODE_WIDTH}" y2="0.75" '
            f'stroke="{p["fg"]}" stroke-opacity="0.72" stroke-width="1.5"/>'
        )
        parts.append(f'  <rect x="0" y="0" width="32" height="2" fill="{top_accent}"/>')
        parts.append(
            f'  <text x="0" y="24" fill="{p["fg"]}" font-family="{mono}" font-size="11" font-weight="600">'
            f'{esc_fn(title)}</text>'
        )
        if hunk:
            hunk_x = round(measure_fn(title, 11, family="mono", bold=True) + 16)
            parts.append(
                f'  <text x="{hunk_x}" y="24" fill="{p["dim"]}" font-family="{mono}" font-size="10.5">{esc_fn(hunk)}</text>'
            )
        del_txt = f"-{dels}"
        add_txt = f"+{adds}"
        parts.append(
            f'  <text x="{CODE_WIDTH}" y="24" text-anchor="end" fill="{p["coral"]}" font-family="{mono}" '
            f'font-size="11" font-weight="600">{del_txt}</text>'
        )
        del_w = measure_fn(del_txt, 11, family="mono", bold=True)
        parts.append(
            f'  <text x="{CODE_WIDTH - del_w - 10:.1f}" y="24" text-anchor="end" fill="{p["teal"]}" '
            f'font-family="{mono}" font-size="11" font-weight="600">{add_txt}</text>'
        )
        parts.append(f'  <line x1="0" y1="35.5" x2="{CODE_WIDTH}" y2="35.5" stroke="{p["border"]}" stroke-width="1"/>')

        y_cur = 46
        row_h = 22
        old_n = old_start
        new_n = new_start
        for idx, row in enumerate(rows):
            y0 = y_cur + idx * row_h
            y_txt = y0 + 15
            op = row["op"]
            if op == "-":
                parts.append(
                    f'  <rect x="0" y="{y0}" width="{CODE_WIDTH}" height="{row_h}" fill="{p["coral"]}" fill-opacity="0.09"/>'
                )
                parts.append(f'  <rect x="0" y="{y0}" width="2.5" height="{row_h}" fill="{p["coral"]}"/>')
                o_str, n_str = str(old_n), ""
                old_n += 1
                sign_color = p["coral"]
            elif op == "+":
                parts.append(
                    f'  <rect x="0" y="{y0}" width="{CODE_WIDTH}" height="{row_h}" fill="{p["teal"]}" fill-opacity="0.09"/>'
                )
                parts.append(f'  <rect x="0" y="{y0}" width="2.5" height="{row_h}" fill="{p["teal"]}"/>')
                o_str, n_str = "", str(new_n)
                new_n += 1
                sign_color = p["teal"]
            else:
                o_str, n_str = str(old_n), str(new_n)
                old_n += 1
                new_n += 1
                sign_color = p["dim"]

            if show_nums:
                if o_str:
                    parts.append(
                        f'  <text x="{old_x}" y="{y_txt}" text-anchor="end" fill="{p["dim"]}" fill-opacity="0.7" '
                        f'font-family="{mono}" font-size="10.5">{o_str}</text>'
                    )
                if n_str:
                    parts.append(
                        f'  <text x="{new_x}" y="{y_txt}" text-anchor="end" fill="{p["dim"]}" fill-opacity="0.7" '
                        f'font-family="{mono}" font-size="10.5">{n_str}</text>'
                    )
            if op in ("+", "-"):
                parts.append(
                    f'  <text x="{sign_x}" y="{y_txt}" fill="{sign_color}" font-family="{mono}" '
                    f'font-size="12.5" font-weight="700">{op}</text>'
                )
            if row["text"]:
                tspans = _tokenize_line(row["text"], lang, p, esc_fn, dimmed=(op == " "))
                parts.append(
                    f'  <text x="{code_x}" y="{y_txt}" font-family="{mono}" font-size="12.5" '
                    f'xml:space="preserve">{tspans}</text>'
                )
            if row["note"]:
                parts.append(
                    f'  <text x="{CODE_WIDTH - 10}" y="{y_txt}" text-anchor="end" fill="{sign_color}" '
                    f'font-family="{sans}" font-size="11.5" font-style="italic">{esc_fn(row["note"])}</text>'
                )

        y_bot = y_cur + len(rows) * row_h + 10
        parts.append(
            f'  <line x1="0" y1="{y_bot + 0.75}" x2="{CODE_WIDTH}" y2="{y_bot + 0.75}" '
            f'stroke="{p["fg"]}" stroke-opacity="0.72" stroke-width="1.5"/>'
        )
        if caption:
            parts.append(
                f'  <text x="0" y="{y_bot + 22}" fill="{p["dim"]}" font-family="{mono}" '
                f'font-size="10" letter-spacing="0.4">{esc_fn(caption)}</text>'
            )
            total_h = y_bot + 32
        else:
            total_h = y_bot + 4
        inner = "\n".join(parts)
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{CODE_WIDTH}" height="{total_h}" '
            f'viewBox="0 0 {CODE_WIDTH} {total_h}" fill="none">\n{inner}\n</svg>\n'
        )

    # variant == "listing"
    lines = _normalize_listing_lines(code.get("lines"), code.get("code"))
    if lines is None or len(lines) < 1 or len(lines) > 30:
        raise ValueError("listing code block requires 1 to 30 valid lines")
    start_line = 1 if code.get("start_line") is None else code.get("start_line")
    if isinstance(start_line, bool) or not isinstance(start_line, int) or start_line < 1:
        raise ValueError("listing start_line must be an integer >= 1")

    num_x, code_x, note_x, _, _ = _compute_listing_geometry(
        lines, show_line_numbers=show_nums, start_line=start_line, measure_fn=measure_fn
    )
    lang = _normalize_lang(code.get("lang"))
    title = _flatten_single_line(code.get("title"))
    meta = _flatten_single_line(code.get("meta")) or _listing_default_meta(lang, len(lines))
    top_accent = color_fn(p, code.get("accent"), "cyan")

    parts.append(
        f'  <line x1="0" y1="0.75" x2="{CODE_WIDTH}" y2="0.75" '
        f'stroke="{p["fg"]}" stroke-opacity="0.72" stroke-width="1.5"/>'
    )
    parts.append(f'  <rect x="0" y="0" width="32" height="2" fill="{top_accent}"/>')
    if title:
        parts.append(
            f'  <text x="0" y="24" fill="{p["fg"]}" font-family="{mono}" font-size="11" font-weight="600">'
            f'{esc_fn(title)}</text>'
        )
    parts.append(
        f'  <text x="{CODE_WIDTH}" y="24" text-anchor="end" fill="{p["dim"]}" font-family="{mono}" '
        f'font-size="10" font-weight="600" letter-spacing="1.0">{esc_fn(meta.upper())}</text>'
    )
    parts.append(f'  <line x1="0" y1="35.5" x2="{CODE_WIDTH}" y2="35.5" stroke="{p["border"]}" stroke-width="1"/>')
    y_cur = 46

    row_h = 22
    if note_x is not None:
        y_body_end = y_cur + len(lines) * row_h + 6
        parts.append(
            f'  <line x1="{note_x - 16:.1f}" y1="{y_cur - 4}" x2="{note_x - 16:.1f}" y2="{y_body_end}" '
            f'stroke="{p["border"]}" stroke-opacity="0.55" stroke-width="1" stroke-dasharray="2 3"/>'
        )

    for idx, ln in enumerate(lines):
        y0 = y_cur + idx * row_h
        y_txt = y0 + 15
        hl = ln["highlight"]
        accent = color_fn(p, ln["accent"], "cyan")
        if hl:
            parts.append(
                f'  <rect x="0" y="{y0}" width="{CODE_WIDTH}" height="{row_h}" fill="{accent}" fill-opacity="0.08"/>'
            )
            parts.append(f'  <rect x="0" y="{y0}" width="2.5" height="{row_h}" fill="{accent}"/>')
        if show_nums:
            ln_fill = accent if hl else p["dim"]
            ln_op = "1" if hl else "0.7"
            parts.append(
                f'  <text x="{num_x}" y="{y_txt}" text-anchor="end" fill="{ln_fill}" fill-opacity="{ln_op}" '
                f'font-family="{mono}" font-size="11">{start_line + idx}</text>'
            )
        if ln["text"]:
            tspans = _tokenize_line(ln["text"], lang, p, esc_fn, dimmed=ln["dim"])
            parts.append(
                f'  <text x="{code_x}" y="{y_txt}" font-family="{mono}" font-size="12.5" '
                f'xml:space="preserve">{tspans}</text>'
            )
        if ln["note"] and note_x is not None:
            note_fill = accent if hl else p["dim"]
            parts.append(
                f'  <text x="{note_x:.1f}" y="{y_txt}" fill="{note_fill}" font-family="{sans}" '
                f'font-size="11.5" font-style="italic">{esc_fn(ln["note"])}</text>'
            )

    y_bot = y_cur + len(lines) * row_h + 10
    parts.append(
        f'  <line x1="0" y1="{y_bot + 0.75}" x2="{CODE_WIDTH}" y2="{y_bot + 0.75}" '
        f'stroke="{p["fg"]}" stroke-opacity="0.72" stroke-width="1.5"/>'
    )
    if caption:
        parts.append(
            f'  <text x="0" y="{y_bot + 22}" fill="{p["dim"]}" font-family="{mono}" '
            f'font-size="10" letter-spacing="0.4">{esc_fn(caption)}</text>'
        )
        total_h = y_bot + 32
    else:
        total_h = y_bot + 4
    inner = "\n".join(parts)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{CODE_WIDTH}" height="{total_h}" '
        f'viewBox="0 0 {CODE_WIDTH} {total_h}" fill="none">\n{inner}\n</svg>\n'
    )
