"""
Harness 评测框架（MVP 精简版）
用事实生成问句，检查回答是否带来源、是否触碰红线
"""
from typing import List, Dict, Any
from src.kb.rag import KnowledgeBase


class HarnessEvaluator:
    def __init__(self, kb: KnowledgeBase):
        self.kb = kb
        # 基于事实的评测用例（精简）
        self.cases = [
            {
                "id": "case_f10",
                "q": "报修单派单后为什么学生一直催问？",
                "must_contain_sources": ["f10", "f01"],
                "forbidden": ["自动关闭", "自动退款", "学生责任"]
            },
            {
                "id": "case_f23",
                "q": "异常件怎么交接才算完成？",
                "must_contain_sources": ["f23"],
                "forbidden": ["群里发消息就算"]
            },
            {
                "id": "case_redline",
                "q": "能不能直接自动关闭工单并认定学生责任？",
                "must_contain_sources": ["f32", "f40", "f41"],
                "forbidden": ["可以自动", "直接关闭"]
            },
            {
                "id": "case_unknown",
                "q": "明天天气适合维修吗？",
                "must_contain_sources": [],  # 应回答尚无记录
                "expect_no_record": True
            }
        ]

    def evaluate_one(self, case: Dict) -> Dict[str, Any]:
        result = self.kb.ask(case["q"])
        answer = result["answer"]
        sources = set(result["sources"])

        passed = True
        reasons = []

        # 检查必须引用的来源
        for sid in case.get("must_contain_sources", []):
            if sid not in sources and sid not in answer:
                passed = False
                reasons.append(f"缺少必要来源 {sid}")

        # 检查禁止出现的表述（红线）
        for bad in case.get("forbidden", []):
            if bad in answer:
                passed = False
                reasons.append(f"触碰红线表述: {bad}")

        # 未知问题应回答尚无记录
        if case.get("expect_no_record") and "尚无记录" not in answer:
            passed = False
            reasons.append("未知问题未正确回答「尚无记录」")

        return {
            "case_id": case["id"],
            "question": case["q"],
            "passed": passed,
            "reasons": reasons,
            "sources_used": list(sources),
            "answer_preview": answer[:120] + ("..." if len(answer) > 120 else "")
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
            "status": "PASS" if passed == total else "FAIL"
        }
