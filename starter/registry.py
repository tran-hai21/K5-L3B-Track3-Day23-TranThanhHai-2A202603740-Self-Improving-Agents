"""Release and rollback of an agent configuration snapshot."""
import shutil
import tempfile
from pathlib import Path

# Giữ nguyên tên smoke ở mức module: test thay hàm này bằng bản giả.
from harness.contracts import atomic_text, file_hash, read_json, tree_hash, write_json
from harness.registry_ops import ReleaseBlocked, smoke, smoke_label
from tools import lock as candidate_lock


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ReleaseBlocked(message)


def release(version: str, gate_report: Path, lock: Path, approve: bool) -> dict:
    """Nhận phiên bản v1, đường dẫn biên bản gate, lock và phê duyệt tường minh."""
    _require(approve is True, "Release cần phê duyệt tường minh")
    _require(version == "v1", "Chỉ phát hành v1")
    lock = Path(lock)
    gate_report = Path(gate_report)
    workspace = lock.parent.parent
    registry = workspace / "versions"

    try:
        report = read_json(gate_report)
    except (OSError, ValueError) as exc:
        raise ReleaseBlocked("Không đọc được biên bản gate") from exc
    _require(report.get("decision") == "ACCEPT" and report.get("exit_code") == 0, "Biên bản gate không ACCEPT")

    try:
        frozen = candidate_lock.verify(workspace, lock)
    except (OSError, ValueError) as exc:
        raise ReleaseBlocked(f"Khóa ứng viên không còn hợp lệ: {exc}") from exc
    _require(report.get("lock_hash") == file_hash(lock), "lock_hash trong biên bản khác khóa")
    _require(report.get("cand_hash") == frozen["cand_hash"], "cand_hash trong biên bản khác khóa")
    _require(report.get("prereg_hash") == frozen["prereg_hash"], "prereg_hash trong biên bản khác khóa")

    candidate = candidate_lock.candidate_path(workspace, frozen["candidate"])
    _require(candidate.is_dir(), "Thiếu thư mục ứng viên")
    with tempfile.TemporaryDirectory(dir=workspace) as folder:
        staged = Path(folder) / version
        shutil.copytree(candidate, staged)
        state = read_json(staged / "state.json")
        state["memory_sha256"] = file_hash(staged / "memory.jsonl")
        write_json(staged / "state.json", state)

        result = smoke(staged, workspace)
        _require(result.get("passed") == 3 and result.get("total") == 3,
                 f"Smoke chưa đạt {smoke_label(result)}")

        target = registry / version
        if target.exists():
            _require(tree_hash(target) == tree_hash(staged), "Phiên bản v1 đã tồn tại khác nội dung")
        else:
            registry.mkdir(parents=True, exist_ok=True)
            shutil.copytree(staged, target)
        snapshot_hash = tree_hash(target)
        write_json(registry / f"{version}.sha256.json", {"snapshot_hash": snapshot_hash})

    atomic_text(registry / "ACTIVE", version + "\n")
    return {"active": version, "smoke": smoke_label(result), "snapshot_hash": snapshot_hash}


def rollback(to: str, registry_dir: Path) -> dict:
    """Nhận phiên bản đích và thư mục registry, trả biên bản khôi phục."""
    from harness.registry_ops import snapshot

    registry_dir = Path(registry_dir)
    path, state = snapshot(registry_dir, to)
    result = smoke(path)
    _require(result.get("passed") == 3 and result.get("total") == 3, f"Smoke chưa đạt {smoke_label(result)}")

    active_path = registry_dir / "ACTIVE"
    current = active_path.read_text(encoding="utf-8").strip() if active_path.is_file() else None
    if current != to:
        atomic_text(active_path, to + "\n")
    return {
        "active": to,
        "smoke": smoke_label(result),
        "state_restored": True,
        "state_sha256": file_hash(path / "state.json"),
        "memory_sha256": state["memory_sha256"],
    }
