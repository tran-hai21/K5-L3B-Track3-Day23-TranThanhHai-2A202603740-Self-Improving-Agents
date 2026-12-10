"""Proposer: send dev-only cards + v0 config, then materialise one config change."""
import json
import shutil
from pathlib import Path

# Cho sẵn trong harness/proposals.py: schema Proposal, bộ đọc JSON nghiêm ngặt và
# hàm ghi diff cùng metadata.
from harness.proposals import Proposal, parse_proposal, write_candidate_record

MUTABLE_FILES = ("system_prompt.md", "memory.jsonl")
EVENT_FIELDS = ("suite", "passed", "attempt", "failed_tags")


def _summary(event: dict) -> dict:
    return {key: event[key] for key in EVENT_FIELDS if key in event}


def build_reflection_prompt(clusters: list[dict], config_dir: Path, max_cards: int = 3) -> list[dict]:
    """Nhận các cụm dev và snapshot v0, trả messages chứa role và content."""
    if type(max_cards) is not int or max_cards < 0:
        max_cards = 0
    limit = min(3, max_cards)
    cards = []
    for cluster in clusters[:limit]:
        if cluster.get("split") != "dev":
            raise ValueError("Chỉ gửi cụm dev cho proposer")
        task_ids = [task for task in cluster.get("task_ids") or [] if isinstance(task, str)]
        events = [_summary(event) for event in cluster.get("evidence") or []
                  if isinstance(event, dict) and isinstance(event.get("event"), dict)]
        cards.append({"key": cluster.get("key"), "count": len(task_ids), "events": events})

    config_dir = Path(config_dir)
    config = {}
    for name in MUTABLE_FILES:
        path = config_dir / name
        if path.is_file():
            config[name] = path.read_text(encoding="utf-8")
    for path in sorted((config_dir / "skills").glob("*.md")):
        if path.is_file():
            config[path.relative_to(config_dir).as_posix()] = path.read_text(encoding="utf-8")

    payload = json.dumps({"split": "dev", "cards": cards, "config": config}, ensure_ascii=False, sort_keys=True)
    return [
        {"role": "system", "content": "You improve a bugfix agent from dev evidence only. "
                                     "Reply with exactly one JSON object matching the proposal schema."},
        {"role": "user", "content": payload},
    ]


def make_candidate(proposal: Proposal, base_dir: Path, out_dir: Path) -> Path:
    """Áp Proposal lên bản sao snapshot base_dir và trả đường dẫn out_dir."""
    base_dir = Path(base_dir)
    out_dir = Path(out_dir)
    if out_dir.exists():
        raise ValueError("Thư mục ứng viên đã tồn tại")

    target = proposal.target_file
    if target not in MUTABLE_FILES and not (target.startswith("skills/") and target.endswith(".md")
                                            and "/" not in target[len("skills/"):]):
        raise ValueError("Đường dẫn mục tiêu ngoài bề mặt được sửa")
    if (out_dir / target).exists() and proposal.change_type == "add_skill":
        raise ValueError("Skill đã tồn tại")

    out_dir.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(base_dir, out_dir)

    destination = out_dir / target
    before = destination.read_text(encoding="utf-8") if destination.is_file() else ""
    if proposal.change_type == "edit_prompt":
        if target != "system_prompt.md":
            raise ValueError("edit_prompt chỉ sửa system_prompt.md")
        after = proposal.content
    elif proposal.change_type == "add_skill":
        if not target.startswith("skills/"):
            raise ValueError("add_skill cần tệp skills/<tên>.md")
        after = proposal.content
    elif proposal.change_type == "add_memory":
        if target != "memory.jsonl":
            raise ValueError("add_memory chỉ nối vào memory.jsonl")
        lines = [line for line in proposal.content.splitlines() if line.strip()]
        if not 1 <= len(lines) <= 5 or any(not isinstance(json.loads(line), dict) for line in lines):
            raise ValueError("Memory cần 1 đến 5 đối tượng JSON")
        after = before + ("\n" if before and not before.endswith("\n") else "") + "\n".join(lines) + "\n"
    else:
        raise ValueError("change_type không hỗ trợ")

    if after == before:
        raise ValueError("Đề xuất không tạo thay đổi nào")
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(after, encoding="utf-8", newline="\n")

    write_candidate_record(out_dir, proposal, before, after)
    return out_dir
