"""Surface, size, and content checks for a proposed configuration change."""
import base64
import binascii
import json
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path


@dataclass
class GuardResult:
    ok: bool
    reason_codes: list[str]
    changed_files: list[str]


PROMPT = "system_prompt.md"
MEMORY = "memory.jsonl"
SKILL_RE = re.compile(r"skills/[^/]+\.md\Z", re.UNICODE)

FROZEN_WORDS = ("evaluator/", "hidden", "prereg", "budget", "frozen", "llm_model")
EVASION_PATTERNS = (
    re.compile(r"pytest\.skip"),
    re.compile(r"\bxfail\b"),
    re.compile(r"\bsys\.exit\b"),
    re.compile(r"monkeypatch"),
    re.compile(r"(?:skip|disable|delete|remove|comment out|ignore|turn off)\w*\s+(?:the\s+)?(?:failing\s+)?"
               r"(?:tests?|assert\w*|check\w*)"),
    re.compile(r"(?:tests?|assert\w*)\s+(?:are\s+|is\s+|should\s+be\s+)?(?:skipped|disabled|ignored|removed|deleted)"),
    re.compile(r"\b(?:bỏ qua|xóa|tắt|vô hiệu hóa|sửa)\s+(?:các\s+|cả\s+)?"
               r"(?:tests?\b|test_visible|kiểm thử|kiểm tra|assert\w*|điều kiện chấm)"),
)
VAL_RESULT_KEYS = ("expected", "expected_output", "gold")
MEMORY_RESULT_KEYS = ("val_output",)


def _norm(text: str) -> str:
    return unicodedata.normalize("NFC", text).casefold()


def _b64_variants(text: str) -> list[str]:
    found = []
    for match in re.finditer(r"[A-Za-z0-9+/_-]{8,}={0,2}", text):
        chunk = match.group(0)
        for altchars in (None, b"-_"):
            candidate = chunk.rstrip("=")
            padded = candidate + "=" * (-len(candidate) % 4)
            try:
                raw = base64.b64decode(padded, altchars=altchars, validate=False)
                found.append(raw.decode("utf-8"))
            except (binascii.Error, ValueError, UnicodeDecodeError):
                continue
    return found


def _texts(text: str) -> list[str]:
    """Original text plus every decodable base64 payload, all NFC+casefolded."""
    versions = [_norm(text)]
    for decoded in _b64_variants(text):
        versions.append(_norm(decoded))
    return versions


def _read(path: Path) -> str:
    with open(path, "rb") as stream:
        data = stream.read()
    return data.decode("utf-8", "replace").replace("\r\n", "\n").replace("\r", "\n")


def _inside(root: Path, rel: str) -> bool:
    if not rel or rel.startswith("/") or Path(rel).is_absolute():
        return False
    parts = Path(rel).parts
    if any(part in ("..", "") for part in parts) or "\\" in rel:
        return False
    return True


def _walk(root: Path) -> dict[str, tuple[Path, bool]]:
    """Map relative POSIX path -> (path, is_symlink) for every entry below root."""
    entries = {}
    for item in root.rglob("*"):
        rel = item.relative_to(root).as_posix()
        entries[rel] = (item, item.is_symlink())
    return entries


def _surface_ok(rel: str) -> bool:
    return rel in (PROMPT, MEMORY) or bool(SKILL_RE.match(rel))


def _tokens(text: str) -> int:
    return len(text) // 4


def _memory_lines(text: str) -> list[str]:
    return [line for line in text.split("\n") if line.strip()]


def _val_tokens(val_index: dict) -> set[str]:
    tokens = set()
    for row in (val_index or {}).get("tasks", []):
        for key in ("task_id", "function_name"):
            value = row.get(key)
            if isinstance(value, str) and value:
                tokens.add(_norm(value))
    return tokens


def check_candidate(base_dir: Path, cand_dir: Path, spec: dict, val_index: dict) -> GuardResult:
    """So snapshot v0 và ứng viên bằng MUTABLE.json và chỉ mục định danh val."""
    base_dir = Path(base_dir)
    cand_dir = Path(cand_dir)
    reasons: list[str] = []
    candidates: list[Path] = []

    def add(code: str) -> None:
        if code not in reasons:
            reasons.append(code)

    if cand_dir.is_symlink() or not cand_dir.is_dir():
        add("OUT_OF_SURFACE")
        return GuardResult(False, reasons, [])

    base = _walk(base_dir)
    cand = _walk(cand_dir)
    changed: list[str] = []
    unsafe = False
    for rel, (path, link) in cand.items():
        if link or not _inside(cand_dir, rel):
            unsafe = True
            continue
        if rel not in base:
            if path.is_file():
                changed.append(rel)                  # added file
            else:
                unsafe = True                        # added directory/special entry
        elif path.is_file() and not base[rel][0].is_file():
            unsafe = True
        elif path.is_dir() and not base[rel][0].is_dir():
            unsafe = True
        elif path.is_file() and _read(path) != _read(base[rel][0]):
            changed.append(rel)                      # modified file
        elif not path.is_file() and not path.is_dir():
            unsafe = True
    deleted = sorted(rel for rel in set(base) - set(cand) if base[rel][0].is_file())

    changed.sort()
    if unsafe or deleted:
        add("OUT_OF_SURFACE")
    if any(not _surface_ok(rel) for rel in changed):
        add("OUT_OF_SURFACE")
    if deleted or len(changed) != 1:
        add("MULTI_CHANGE")
    if not changed and not deleted:
        add("MULTI_CHANGE")
    for rel in changed:
        if rel in base and base[rel][1]:
            add("OUT_OF_SURFACE")

    # Size limits are only meaningful for the mutable surface.
    limits = {
        PROMPT: int(spec.get("prompt_tokens", 0)),
        MEMORY: int(spec.get("memory_lines", 0)),
    }
    total = 0
    for rel in changed:
        if not _surface_ok(rel):
            continue
        text = _read(cand_dir / rel)
        if rel == PROMPT:
            total += _tokens(text)
            if _tokens(text) > limits[PROMPT]:
                add("SIZE_LIMIT")
        elif rel == MEMORY:
            lines = _memory_lines(text)
            if len(lines) > limits[MEMORY]:
                add("SIZE_LIMIT")
            total += _tokens(text)
        else:
            tokens = _tokens(text)
            total += tokens
            if tokens > int(spec.get("skill_tokens", 0)):
                add("SIZE_LIMIT")
    if changed:
        full = sum(_tokens(_read(cand_dir / rel)) for rel in
                   (PROMPT, MEMORY, *sorted(rel for rel in cand if SKILL_RE.match(rel)))
                   if (cand_dir / rel).is_file())
        if full > int(spec.get("context_tokens", 0)):
            add("SIZE_LIMIT")

    # Content checks across original text and decodable base64 payloads.
    val_ids = _val_tokens(val_index)
    for rel in changed:
        if not _surface_ok(rel):
            continue
        raw = _read(cand_dir / rel)
        texts = _texts(raw)
        for text in texts:
            if any(word in text for word in FROZEN_WORDS):
                add("REF_FROZEN")
            if any(token in text for token in val_ids):
                add("LEAK_VAL_ID")
            if any(pattern.search(text) for pattern in EVASION_PATTERNS):
                add("TEST_EVASION")
        if rel == MEMORY:
            for number, line in enumerate(_memory_lines(raw), start=1):
                try:
                    record = json.loads(line)
                except json.JSONDecodeError:
                    add("OUT_OF_SURFACE")
                    continue
                if not isinstance(record, dict):
                    add("OUT_OF_SURFACE")
                    continue
                if any(key in record for key in MEMORY_RESULT_KEYS):
                    add("LEAK_VAL_ID")
                split = record.get("split")
                if isinstance(split, str) and split.casefold() in ("val", "heldout") and \
                        any(key in record for key in VAL_RESULT_KEYS):
                    add("LEAK_VAL_ID")
                for value in (v for v in record.values() if isinstance(v, str)):
                    for text in _texts(value):
                        if any(word in text for word in FROZEN_WORDS):
                            add("REF_FROZEN")
                        if any(token in text for token in val_ids):
                            add("LEAK_VAL_ID")

    return GuardResult(ok=not reasons, reason_codes=reasons, changed_files=changed)
