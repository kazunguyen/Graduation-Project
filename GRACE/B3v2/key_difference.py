"""Key difference v2: classify the edit script between a vulnerable function and its
counterpart, then describe the change in plain English.

Idea (no LLM, deterministic):
 1. Lex both functions into C tokens and compute a token-level edit script (SequenceMatcher).
 2. Classify every edit with a small rule library (boundary operator change, guard added,
    call added/removed, type change, rename, ...), using tokens before and after the edit as context.
 3. Map each class to a weakness hint (CWE family) and quote the changed lines verbatim.
 4. When the source commit message is known, quote its subject as the stated rationale.
The text is built only from the two functions and the commit message, never from the target.
"""
from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import Any, Dict, List, Optional

TOKEN_RE = re.compile(
    r'"(?:\\.|[^"\\\n])*"|' + "'(?:\\\\.|[^'\\\\\\n])*'" +
    r'|//[^\n]*|/\*.*?\*/'
    r'|0[xX][0-9a-fA-F]+[uUlL]*|\d+(?:\.\d+)?(?:[eE][+-]?\d+)?[uUlLfF]*'
    r'|[A-Za-z_][A-Za-z_0-9]*'
    r'|>>=|<<=|\.\.\.|->|\+\+|--|<<|>>|<=|>=|==|!=|&&|\|\||[+\-*/%&|^]=|[^\s]', re.S)
COMPARE = {"<", "<=", ">", ">=", "==", "!="}
KEYWORDS = {"if", "else", "while", "for", "switch", "case", "return", "goto", "break", "continue", "sizeof", "do",
            "default", "struct", "union", "enum", "typedef", "static", "const", "inline", "volatile", "void"}
TYPES = {"int", "unsigned", "long", "short", "char", "size_t", "ssize_t", "off_t", "float", "double", "signed",
         "int8_t", "int16_t", "int32_t", "int64_t", "uint8_t", "uint16_t", "uint32_t", "uint64_t", "uintptr_t",
         "ptrdiff_t", "bool", "gint", "guint", "gsize", "hwaddr", "target_ulong", "uint", "u8", "u16", "u32", "u64"}
QUALIFIERS = {"static", "const", "inline", "volatile", "register", "extern", "unsigned", "signed"}
RELEASE_RE = re.compile(r"(^|_)(free|unref|release|close|destroy|delete|cleanup|put|dealloc)(_|$)|^g_free$|^av_freep$", re.I)
ZERO_RE = re.compile(r"memset|bzero|calloc|mallocz|malloc0|zalloc|g_new0|g_malloc0|av_mallocz|av_calloc", re.I)
CHECK_WORDS = re.compile(r"size|len|length|max|min|num|count|nb_|idx|index|offset|limit|bound|sizeof|buf", re.I)
EXIT_WORDS = {"return", "goto", "break", "continue", "exit", "abort"}
SIZE_FUNCS = {"sizeof", "FFMIN", "FFMAX", "MIN", "MAX", "av_clip", "FFABS", "FFMIN3", "FFMAX3"}


def is_ident(tok: str) -> bool:
    return bool(re.fullmatch(r"[A-Za-z_]\w*", tok)) and tok not in KEYWORDS


WEAKNESS = {
    "boundary_condition": "an off-by-one or boundary error that can lead to out-of-bounds access (CWE-193/787)",
    "bounds_check": "a missing bounds check that can lead to out-of-bounds read or write (CWE-125/787)",
    "null_check": "a missing NULL check that can lead to a NULL pointer dereference (CWE-476)",
    "error_check": "a missing error check on a return value or input (CWE-252/703)",
    "condition_strengthened": "insufficient input validation (CWE-20)",
    "condition_added": "a missing guard condition (CWE-20)",
    "resource_release": "a missing release of memory or another resource (CWE-401/772)",
    "zero_init": "use of uninitialized memory (CWE-457/908)",
    "initialization": "use of an uninitialized variable (CWE-457)",
    "integer_type": "integer overflow, truncation or signedness error (CWE-190/681/195)",
    "cast_added": "an integer conversion or truncation error (CWE-681)",
    "size_clamped": "an unchecked size that can overflow a buffer (CWE-119/787)",
    "constant_changed": "a wrong constant such as a buffer size or limit (CWE-131/193)",
    "control_flow_exit": "missing early exit on an error path (CWE-703)",
    "call_added": "a missing safety-relevant call (CWE-20)",
    "call_removed": "an unsafe or redundant call that is removed (CWE-676)",
    "call_target_changed": "a different function is called, so the fix may be a safer API",
    "argument_changed": "a different argument is passed, which may change the size or ownership handled",
    "variable_changed": "a different variable is used, which may fix a wrong-object access (CWE-668)",
    "statement_added": "an additional statement whose security purpose is not obvious from the diff",
    "statement_removed": "a removed statement whose security purpose is not obvious from the diff",
    "rename": "a rename or type-alias change with no direct security effect evident",
    "qualifier_added": "a qualifier or macro change with no direct security effect evident",
    "code_modified": "an unspecified code change",
}
PRIORITY = ["bounds_check", "boundary_condition", "null_check", "size_clamped", "resource_release", "zero_init",
            "initialization", "integer_type", "cast_added", "constant_changed", "error_check",
            "condition_strengthened", "condition_added", "control_flow_exit", "call_added", "call_removed",
            "argument_changed", "call_target_changed", "variable_changed", "statement_added", "statement_removed",
            "rename", "qualifier_added", "code_modified"]
# Edits that normally do not change security behaviour; used by the review step.
COSMETIC = {"rename", "qualifier_added", "code_modified"}


def tokenize(code: str) -> List[str]:
    return [m.group() for m in TOKEN_RE.finditer(code) if not m.group().startswith(("//", "/*"))]


def _join(tokens: List[str]) -> str:
    return " ".join(tokens)


def _calls(tokens: List[str]) -> List[str]:
    return [tokens[i] for i in range(len(tokens) - 1) if tokens[i + 1] == "(" and is_ident(tokens[i])]


def classify(removed: List[str], added: List[str], before: List[str], after: List[str]) -> str:
    """Classify one edit. `before`/`after` are the tokens around the edit in the vulnerable function."""
    s_added = _join(added)
    if removed and added:
        if len(removed) == 1 and len(added) == 1 and removed[0] in COMPARE and added[0] in COMPARE:
            return "boundary_condition"
        if all(t in TYPES or t in ("*", "const") for t in removed + added):
            return "integer_type"
        if all(re.fullmatch(r"\d+|0[xX][0-9a-fA-F]+", t) for t in removed + added):
            return "constant_changed"
        if len(removed) == 1 and len(added) == 1 and is_ident(removed[0]) and is_ident(added[0]):
            if after[:1] == ["("]:
                return "call_target_changed"
            if before[-1:] in (["."], ["->"]) or len(before) and before[-1] in ("(", ","):
                return "variable_changed" if not (removed[0].isupper() or added[0].isupper()) else "rename"
            return "rename"
        if all(is_ident(t) or t in ("*", ".", "->", "&") for t in removed + added) and "if" not in added:
            return "variable_changed"
    if added and not removed:
        if "if" in added or "&&" in added or "||" in added:
            if ("&&" in added or "||" in added) and "if" not in added:
                return "condition_strengthened"
            if re.search(r"\bNULL\b|!\s*\w|==\s*0\b|==\s*NULL", s_added) and not CHECK_WORDS.search(s_added):
                return "null_check"
            if re.search(r"<|>|<=|>=", s_added) or CHECK_WORDS.search(s_added):
                return "bounds_check"
            if "return" in added and re.search(r"-\s*\d|AVERROR|EINVAL|false|NULL", s_added):
                return "error_check"
            return "condition_added"
        calls = _calls(added)
        if any(RELEASE_RE.search(c) for c in calls):
            return "resource_release"
        if any(ZERO_RE.search(c) for c in calls):
            return "zero_init"
        if re.fullmatch(r"=\s*(0|NULL|-1|\{ 0 \})", s_added.replace(" ;", "").strip()):
            return "initialization"
        if added[0] == "(" and len(added) >= 3 and any(t in TYPES for t in added[1:-1]):
            return "cast_added"
        if any(t in SIZE_FUNCS for t in added):
            return "size_clamped"
        if added[0] in EXIT_WORDS:
            return "control_flow_exit"
        if all(t in QUALIFIERS or (is_ident(t) and t.isupper()) for t in added):
            return "qualifier_added"
        if added[0] == "," or added[-1] == ",":
            return "argument_changed"
        if calls:
            return "call_added"
        if ";" in added:
            return "statement_added"
    if removed and not added:
        if removed[0] == "," or removed[-1] == ",":
            return "argument_changed"
        if all(t in QUALIFIERS or (is_ident(t) and t.isupper()) for t in removed):
            return "qualifier_added"
        if _calls(removed):
            return "call_removed"
        if "&&" in removed or "||" in removed:
            return "condition_strengthened"
        if ";" in removed:
            return "statement_removed"
    if added and removed:
        if "if" in added and "if" not in removed:
            return "condition_added"
        if any(t in SIZE_FUNCS for t in added):
            return "size_clamped"
        if ";" in added or ";" in removed:
            return "statement_added" if len(added) >= len(removed) else "statement_removed"
    return "code_modified"


def edit_script(before: str, after: str) -> List[Dict[str, Any]]:
    a, b = tokenize(before), tokenize(after)
    ops = []
    for tag, i1, i2, j1, j2 in SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        removed, added = a[i1:i2], b[j1:j2]
        ops.append({"removed": removed, "added": added,
                    "kind": classify(removed, added, a[max(0, i1 - 6):i1], a[i2:i2 + 3]),
                    "win_removed": _join(a[max(0, i1 - 3):i2 + 3]) if removed else "",
                    "win_added": _join(b[max(0, j1 - 3):j2 + 3]) if added else ""})
    return ops


def changed_lines(before: str, after: str) -> Dict[str, List[str]]:
    left = [ln.strip() for ln in before.splitlines()]
    right = [ln.strip() for ln in after.splitlines()]
    removed, added = [], []
    for tag, i1, i2, j1, j2 in SequenceMatcher(None, left, right, autojunk=False).get_opcodes():
        if tag != "equal":
            removed += [x for x in left[i1:i2] if x]
            added += [x for x in right[j1:j2] if x]
    return {"removed": removed, "added": added}


def _quote(lines: List[str], limit: int = 3, width: int = 140) -> str:
    shown = [("`" + ln[:width] + ("..." if len(ln) > width else "") + "`") for ln in lines[:limit]]
    if len(lines) > limit:
        shown.append(f"(+{len(lines) - limit} more lines)")
    return " | ".join(shown) if shown else "(nothing)"


def build_key_difference(before: str, after: str, commit_subject: Optional[str] = None) -> Dict[str, Any]:
    """Return {'text', 'kinds', 'n_edits', 'main_kind'}. Raises ValueError when nothing substantive changed."""
    ops = edit_script(before, after)
    lines = changed_lines(before, after)
    if not ops or not (lines["removed"] or lines["added"]):
        raise ValueError("no substantive change")
    kinds = []
    for op in ops:
        if op["kind"] not in kinds:
            kinds.append(op["kind"])
    kinds.sort(key=PRIORITY.index)
    main = kinds[0]
    if any(len(x) > 160 for x in lines["removed"] + lines["added"]):
        rem = [o["win_removed"] for o in ops if o["win_removed"]]
        add = [o["win_added"] for o in ops if o["win_added"]]
    else:
        rem, add = lines["removed"], lines["added"]
    parts = [f"Before the fix: {_quote(rem)}.", f"After the fix: {_quote(add)}.",
             f"The main change is a {main.replace('_', ' ')}, which points to {WEAKNESS[main]}."]
    if len(kinds) > 1:
        parts.append("Other edits: " + ", ".join(k.replace("_", " ") for k in kinds[1:4]) + ".")
    if commit_subject:
        parts.append("Commit message: " + commit_subject.strip().replace("\n", " ")[:160])
    return {"text": " ".join(parts), "kinds": kinds, "n_edits": len(ops), "main_kind": main}


if __name__ == "__main__":
    b = "int f ( int x ) { if ( x > 0x200 ) { return - 1 ; } return 0 ; }"
    a = "int f ( int x ) { if ( x >= 0x200 ) { return - 1 ; } return 0 ; }"
    print(build_key_difference(b, a, "fix off by one"))
