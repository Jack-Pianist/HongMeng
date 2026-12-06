"""
只读快照：报修单、三口径指标、异常认领。

状态只来自 src/data 里的合成快照。不认识的单号或日期返回缺失，不编造。
认领记录留在进程内存里，重启后清空，也不会回写原始 JSON。
"""
import json
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, Optional, Tuple

DATA_DIR = Path(__file__).resolve().parent / "data"
CN_TZ = timezone(timedelta(hours=8))
CLAIM_ROLES = {"worker", "admin", "manager"}

NODE_LABELS: Dict[str, str] = {}
REASON_LABELS: Dict[str, str] = {}
EXPLAIN_QUERIES: Dict[str, str] = {}
TICKETS: Dict[str, dict] = {}
METRICS: Dict[str, dict] = {}
CLAIMS: Dict[str, dict] = {}


def _load():
    global NODE_LABELS, REASON_LABELS, EXPLAIN_QUERIES, TICKETS, METRICS
    labels = json.loads((DATA_DIR / "labels.json").read_text(encoding="utf-8"))
    NODE_LABELS = labels.get("nodes", {})
    REASON_LABELS = labels.get("reasons", {})
    EXPLAIN_QUERIES = labels.get("explain_queries", {})
    tickets = json.loads((DATA_DIR / "tickets.json").read_text(encoding="utf-8"))
    TICKETS = {item["id"]: item for item in tickets}
    METRICS = json.loads((DATA_DIR / "metrics.json").read_text(encoding="utf-8"))


def reload_snapshots():
    """测试或手动刷新时重新读取 JSON。认领记录不在这里清空。"""
    _load()


def clear_claims():
    CLAIMS.clear()


def _now_text() -> str:
    return datetime.now(CN_TZ).strftime("%Y-%m-%d %H:%M")


def public_view(ticket_id: str) -> Optional[dict]:
    base = TICKETS.get(ticket_id)
    if base is None:
        return None
    view = deepcopy(base)
    claim = CLAIMS.get(ticket_id)
    if claim:
        view["exception_open"] = False
        view["claimant"] = claim["claimant"]
        view["worker"] = claim["claimant"]
        view["timeline"] = list(view["timeline"]) + [
            {
                "node": "exception_claimed",
                "label": "异常已认领",
                "time": claim["time"],
                "operator": claim["claimant_name"],
            }
        ]
    return view


def can_view(user, ticket: dict) -> bool:
    role = getattr(user, "role", None)
    if role in ("admin", "supervisor"):
        return True
    if role == "student":
        return ticket.get("student") == user.username
    if role == "manager":
        building = getattr(user, "building", None)
        return bool(building) and ticket.get("building") == building
    if role == "worker":
        if ticket.get("worker") == user.username:
            return True
        if ticket.get("exception_open") and not ticket.get("worker"):
            return True
        return False
    return False


def access_ticket(user, ticket_id: str) -> Tuple[str, Optional[dict]]:
    """返回 (ok|missing|forbidden, 视图)。"""
    if ticket_id not in TICKETS:
        return "missing", None
    view = public_view(ticket_id)
    if not can_view(user, view):
        return "forbidden", None
    return "ok", view


def status_payload(view: dict) -> dict:
    timeline = []
    for item in view.get("timeline", []):
        node = item.get("node")
        timeline.append(
            {
                "node": node,
                "label": item.get("label") or NODE_LABELS.get(node, node),
                "time": item.get("time"),
                "operator": item.get("operator"),
            }
        )
    reason = view.get("waiting_reason")
    return {
        "ticket_id": view["id"],
        "title": view.get("title"),
        "building": view.get("building"),
        "current_node": view.get("current_node"),
        "node_label": NODE_LABELS.get(view.get("current_node"), view.get("current_node")),
        "timeline": timeline,
        "waiting_reason": reason,
        "waiting_reason_label": REASON_LABELS.get(reason) if reason else None,
        "claimant": view.get("claimant"),
        "exception_open": bool(view.get("exception_open")),
    }


def explain_question(view: dict) -> str:
    reason = view.get("waiting_reason") or ""
    if reason and reason in EXPLAIN_QUERIES:
        return EXPLAIN_QUERIES[reason]
    node = view.get("current_node") or ""
    if node in EXPLAIN_QUERIES:
        return EXPLAIN_QUERIES[node]
    return "报修单当前状态是什么？"


def explanation_text(view: dict, kb_answer: str) -> str:
    reason = view.get("waiting_reason")
    reason_label = REASON_LABELS.get(reason, "无额外等待原因") if reason else "无额外等待原因"
    node_label = NODE_LABELS.get(view.get("current_node"), view.get("current_node"))
    head = (
        f"报修单 {view['id']}《{view.get('title') or ''}》当前节点为{node_label}"
        f"（{reason_label}）。状态来自只读快照，不会回写原系统。\n\n"
    )
    return head + kb_answer


def completion_metrics(date: str) -> Optional[dict]:
    row = METRICS.get(date)
    if not row:
        return None
    submit = int(row["submit_completed"])
    repair = int(row["repair_completed"])
    accept = int(row["accept_completed"])
    diff = submit - accept
    rate = round(diff / submit, 3) if submit else 0.0
    return {
        "date": date,
        "submit_completed": submit,
        "repair_completed": repair,
        "accept_completed": accept,
        "diff": diff,
        "diff_rate": rate,
        "note": row.get("note"),
    }


def claim_exception(user, ticket_id: str, note: Optional[str]) -> Tuple[str, Optional[dict]]:
    """
    返回码：missing / forbidden / forbidden_role / not_exception / already / ok
    """
    if ticket_id not in TICKETS:
        return "missing", None
    view = public_view(ticket_id)
    if not can_view(user, view):
        return "forbidden", None
    if user.role not in CLAIM_ROLES:
        return "forbidden_role", None
    if ticket_id in CLAIMS:
        return "already", {"claimant": CLAIMS[ticket_id]["claimant_name"]}
    if not view.get("exception_open"):
        return "not_exception", None

    cleaned = (note or "").strip()
    if len(cleaned) > 200:
        cleaned = cleaned[:200]
    record = {
        "claimant": user.username,
        "claimant_name": user.full_name or user.username,
        "note": cleaned or None,
        "time": _now_text(),
    }
    CLAIMS[ticket_id] = record
    return "ok", {
        "ticket_id": ticket_id,
        "status": "claimed",
        "claimant": record["claimant"],
        "claimant_name": record["claimant_name"],
        "note": record["note"],
        "message": "异常已认领，责任转移到接手人（对应 f23）。系统不会自动关单。",
    }


_load()
