import json
from dataclasses import dataclass


class SplitError(ValueError):
    pass


@dataclass
class Cluster:
    key: str
    task_ids: list[str]
    evidence: list[dict]
    hypothesis: str = ""
    split: str = "dev"


SUPPORTED_SPLIT = "dev"


def load_dev_trace(path: str) -> list[dict]:
    """Đọc tệp UTF-8 JSONL tại path, trả danh sách object theo thứ tự tệp.

    Bỏ dòng trắng, tệp rỗng cho danh sách rỗng. Một dòng thiếu split hoặc
    có split khác dev làm hỏng cả lượt đọc và gây SplitError. Tệp thiếu gây
    OSError, JSON lỗi gây ValueError. Ví dụ 2 dòng dev và 1 dòng trắng cho 2 row.
    """
    rows = []
    with open(path, encoding="utf-8") as stream:
        for number, line in enumerate(stream, start=1):
            if not line.strip():
                continue
            row = json.loads(line)
            if not isinstance(row, dict):
                raise ValueError(f"Dòng {number} không phải object JSON")
            split = row.get("split")
            if split is None:
                raise SplitError(f"Dòng {number} thiếu split")
            if split != SUPPORTED_SPLIT:
                raise SplitError(f"Dòng {number} có split {split!r}, chỉ nhận dev")
            rows.append(row)
    return rows


def _cluster_key(row: dict) -> str | None:
    tags = row.get("failed_tags") or []
    if not isinstance(tags, list) or not tags:
        return None
    family = row.get("family")
    if not isinstance(family, str) or not family:
        return None
    return f"{family}:{tags[0]}"


def cluster_failures(rows: list[dict], min_size: int = 3) -> list[Cluster]:
    """Nhận trace dev và kích thước cụm tối thiểu, trả các Cluster tất định.

    Cụm dùng khóa family:tag đầu tiên, chỉ gồm tác vụ trượt, tính task_id
    duy nhất. Evidence lưu tối thiểu 2 event test_result thật dưới dạng
    {task_id, split, event}. hypothesis ban đầu rỗng. Loại cụm nhỏ hoặc
    thiếu evidence. Từ chối split khác dev bằng SplitError và min_size < 1
    bằng ValueError.
    """
    if type(min_size) is not int or min_size < 1:
        raise ValueError("min_size phải là số nguyên từ 1")
    for row in rows:
        if row.get("split") != SUPPORTED_SPLIT:
            raise SplitError("Chỉ phân tích trace dev")

    grouped: dict[str, dict] = {}
    for row in rows:
        if row.get("passed") is True:
            continue
        task_id = row.get("task_id")
        key = _cluster_key(row)
        if not isinstance(task_id, str) or not task_id or key is None:
            continue
        bucket = grouped.setdefault(key, {"order": [], "seen": set(), "evidence": []})
        if task_id not in bucket["seen"]:
            bucket["seen"].add(task_id)
            bucket["order"].append(task_id)
        for event in row.get("events") or []:
            if isinstance(event, dict) and event.get("type") == "test_result":
                bucket["evidence"].append({"task_id": task_id, "split": row["split"], "event": event})

    clusters = []
    for key in sorted(grouped):
        bucket = grouped[key]
        if len(bucket["order"]) < min_size or len(bucket["evidence"]) < 2:
            continue
        clusters.append(Cluster(key=key, task_ids=list(bucket["order"]), evidence=list(bucket["evidence"])))
    return clusters
