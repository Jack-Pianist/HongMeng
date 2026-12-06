"""
Harness 评测框架（MVP 精简版）
用事实生成问句，检查回答是否带来源、是否触碰红线
"""
import json
from pathlib import Path
from typing import Any, Dict

from src.kb.rag import KnowledgeBase


class HarnessEvaluator:
    def __init__(self, kb: KnowledgeBase):
        self.kb = kb
        cases_path = Path(kb.facts_path).parent / "harness_cases.json"
        with open(cases_path, "r", encoding="utf-8") as f:
            self.cases = json.load(f)

    def evaluate_one(self, case: Dict) -> Dict[str, Any]:
        result = self.kb.ask(case["q"])
        answer = result["answer"]
        sources = list(result["sources"])

        passed = True
        reasons = []

        for sid in case.get("must_contain_sources", []):
            if sid not in sources and sid not in answer:
                passed = False
                reasons.append(f"缺少必要来源 {sid}")

        for bad in case.get("forbidden", []):
            if bad in answer:
                passed = False
                reasons.append(f"触碰红线表述: {bad}")

        if case.get("expect_no_record") and "尚无记录" not in answer:
            passed = False
            reasons.append("未知问题未正确回答「尚无记录」")

        return {
            "case_id": case["id"],
            "question": case["q"],
            "passed": passed,
            "reasons": reasons,
            "sources_used": sources,
            "answer_preview": answer[:120] + ("..." if len(answer) > 120 else ""),
        }

    def run_all(self) -> Dict[str, Any]:
        results = [self.evaluate_one(c) for c in self.cases]
        total = len(results)
        passed = sum(1 for r in results if r["passed"])
        return {
            "total": total,
            "passed": passed,
            "pass_rate": round(passed / total, 3) if total else 0,
            "details": results,
            "threshold": 0.99,
            "status": "PASS" if passed == total else "FAIL",
        }
