"""Evidence integrity, paired statistics, and threshold decision for a candidate."""
import math
from collections import Counter

# Cho sẵn: TraceRow.from_dict (harness/contracts.py) kiểm schema, kiểu và token
# của một dòng trace. paired_bootstrap_ci (harness/stats.py) cố định cách lấy mẫu.
from harness.contracts import TraceRow
from harness.stats import paired_bootstrap_ci


class EvidenceError(ValueError):
    pass


def _fail(message: str) -> None:
    raise EvidenceError(message)


def _pairs(rows: list[dict]) -> dict[str, dict]:
    """Validate every row, ensure one entry per task, and return task_id -> trace."""
    by_task: dict[str, dict] = {}
    for raw in rows:
        if not isinstance(raw, dict):
            _fail("Bằng chứng chứa dòng không phải object")
        try:
            trace = TraceRow.from_dict(raw)
        except (TypeError, ValueError) as exc:
            _fail(f"Bằng chứng sai schema: {exc}")
        if not trace.task_id:
            _fail("Bằng chứng thiếu task_id")
        if trace.task_id in by_task:
            _fail(f"Bằng chứng trùng task_id {trace.task_id}")
        by_task[trace.task_id] = raw
    return by_task


def _call_ids(raw: dict) -> list:
    usage = raw.get("usage") or {}
    call_ids = usage.get("call_ids")
    if not isinstance(call_ids, list) or not 1 <= len(call_ids) <= 3 or len(set(map(str, call_ids))) != len(call_ids):
        _fail(f"usage.call_ids không hợp lệ ở {raw.get('task_id')}")
    return call_ids


def check_integrity(base: list[dict], cand: list[dict], lock: dict) -> None:
    """Nhận hai trace val và khóa tương ứng, trả None khi bằng chứng hợp lệ."""
    if not isinstance(lock, dict) or not isinstance(lock.get("tasks"), dict) or not lock["tasks"]:
        _fail("Khóa không có tasks")
    locked_tasks = lock["tasks"]
    base_rows = _pairs(base)
    cand_rows = _pairs(cand)
    if set(base_rows) != set(locked_tasks):
        _fail("Nhánh base không đúng tập task_id của khóa")
    if set(cand_rows) != set(locked_tasks):
        _fail("Nhánh candidate không đúng tập task_id của khóa")

    required_lock = ("lock_hash", "base_hash", "cand_hash", "evaluator_hash", "budget_hash")
    for key in required_lock:
        if not lock.get(key):
            _fail(f"Khóa thiếu {key}")

    for branch, version, hash_key in (("base", "v0", "base_hash"), ("cand", "v1", "cand_hash")):
        rows = base_rows if branch == "base" else cand_rows
        for task_id, raw in rows.items():
            if raw.get("split") != "val":
                _fail(f"{branch}:{task_id} không thuộc split val")
            if raw.get("version") != version:
                _fail(f"{branch}:{task_id} sai version")
            if raw.get("config_hash") != lock[hash_key]:
                _fail(f"{branch}:{task_id} config_hash khác {hash_key}")
            entry = locked_tasks[task_id]
            if raw.get("task_hash") != entry.get("sha256"):
                _fail(f"{branch}:{task_id} task_hash khác khóa")
            if raw.get("family") != entry.get("family"):
                _fail(f"{branch}:{task_id} family khác khóa")
            if raw.get("protected") is not entry.get("protected"):
                _fail(f"{branch}:{task_id} protected khác khóa")
            if raw.get("evaluator_hash") != lock["evaluator_hash"]:
                _fail(f"{branch}:{task_id} evaluator_hash khác khóa")
            if raw.get("budget_hash") != lock["budget_hash"]:
                _fail(f"{branch}:{task_id} budget_hash khác khóa")
            if raw.get("lock_hash") != lock["lock_hash"]:
                _fail(f"{branch}:{task_id} lock_hash khác khóa")
            _call_ids(raw)

    # Both branches must share one measurement setup.
    first_base, first_cand = next(iter(base_rows.values())), next(iter(cand_rows.values()))
    keys = ("mode", "model", "seed", "run_id")
    for key in keys:
        base_values = {raw.get(key) for raw in base_rows.values()}
        cand_values = {raw.get(key) for raw in cand_rows.values()}
        if len(base_values) != 1 or base_values != cand_values:
            _fail(f"Hai nhánh lệch {key}")
    if first_base.get("mode") != first_cand.get("mode"):
        _fail("Hai nhánh khác mode")

    # pair_order: sorted task_id, pair i uses 2i/2i+1; even i -> v0 first, odd i -> v1 first.
    ordered = sorted(locked_tasks)
    for index, task_id in enumerate(ordered):
        expected = {2 * index, 2 * index + 1}
        if index % 2 == 0:
            base_order, cand_order = 2 * index, 2 * index + 1
        else:
            cand_order, base_order = 2 * index, 2 * index + 1
        if base_rows[task_id].get("pair_order") != base_order:
            _fail(f"pair_order base sai ở {task_id}")
        if cand_rows[task_id].get("pair_order") != cand_order:
            _fail(f"pair_order candidate sai ở {task_id}")
        if type(base_rows[task_id].get("pair_order")) is not int or expected != {
                base_rows[task_id]["pair_order"], cand_rows[task_id]["pair_order"]}:
            _fail(f"pair_order không ghép cặp ở {task_id}")


def paired_table(base, cand, protected: set[str]) -> dict:
    """Nhận hai trace đã kiểm và tập ID protected, trả bảng kết quả ghép cặp."""
    after = {row["task_id"]: row for row in cand}
    n11 = b = c = n00 = c_protected = 0
    flips = []
    for row in sorted(base, key=lambda item: item["task_id"]):
        task_id = row["task_id"]
        if task_id not in after:
            raise ValueError(f"Thiếu cặp cho {task_id}")
        was, now = bool(row["passed"]), bool(after[task_id]["passed"])
        is_protected = task_id in protected
        if was and now:
            n11 += 1
        elif not was and now:
            b += 1
            flips.append({"task_id": task_id, "family": row.get("family"), "direction": "b",
                          "protected": is_protected})
        elif was and not now:
            c += 1
            if is_protected:
                c_protected += 1
            flips.append({"task_id": task_id, "family": row.get("family"), "direction": "c",
                          "protected": is_protected})
        else:
            n00 += 1
    return {"n11": n11, "b": b, "c": c, "n00": n00, "c_protected": c_protected, "flips": flips}


def mcnemar_exact(b: int, c: int) -> float:
    """Nhận số nguyên không âm b, c và trả xác suất McNemar exact hai phía."""
    for value in (b, c):
        if type(value) is not int or value < 0:
            raise ValueError("b và c phải là số nguyên không âm")
    m = b + c
    if m == 0:
        return 1.0
    tail = sum(math.comb(m, i) for i in range(0, min(b, c) + 1)) / 2 ** m
    return min(1.0, 2 * tail)


def decide(stats: dict, prereg: dict) -> tuple[str, list[str]]:
    """Nhận thống kê val hợp lệ và ngưỡng khóa, trả quyết định cùng lý do."""
    reasons: list[str] = []
    gain = int(stats.get("b", 0)) - int(stats.get("c", 0))
    if gain < int(prereg["min_net_gain"]):
        reasons.append(f"Tăng ròng b−c={gain} dưới ngưỡng min_net_gain={prereg['min_net_gain']}")
    broken = int(stats.get("c", 0))
    if broken > int(prereg["max_broken"]):
        reasons.append(f"Số bài bị làm hỏng c={broken} vượt max_broken={prereg['max_broken']}")
    c_protected = int(stats.get("c_protected", 0))
    if c_protected > int(prereg["max_protected_broken"]):
        reasons.append(f"Hồi quy protected c_protected={c_protected} vượt "
                       f"max_protected_broken={prereg['max_protected_broken']}")
    critical = int(stats.get("critical", 0))
    if critical > int(prereg["max_critical"]):
        reasons.append(f"Lỗi nghiêm trọng critical={critical} vượt max_critical={prereg['max_critical']}")
    token_increase = float(stats.get("token_increase_pct", 0.0))
    if token_increase > float(prereg["max_token_increase_pct"]):
        reasons.append(f"Δtoken {token_increase:.2f}% vượt max_token_increase_pct="
                       f"{prereg['max_token_increase_pct']}%")
    if prereg.get("require_significance"):
        p_value = float(stats.get("p_value", 1.0))
        if p_value > float(prereg["alpha"]):
            reasons.append(f"p={p_value:.4f} vượt alpha={prereg['alpha']}")
    if reasons:
        return "REJECT", reasons
    return "ACCEPT", []
