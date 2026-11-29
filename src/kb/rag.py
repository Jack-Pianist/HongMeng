"""
简易知识库：关键词检索 + 事实引用（MVP 版，后续可换向量检索）
"""
import json
from pathlib import Path
from typing import List, Dict, Any
import re


class KnowledgeBase:
    def __init__(self, facts_path: Path):
        self.facts: List[Dict] = []
        if facts_path.exists():
            with open(facts_path, "r", encoding="utf-8") as f:
                self.facts = json.load(f)
        # 简易倒排（关键词 → 事实 id）
        self.index = {}
        for fact in self.facts:
            tokens = self._tokenize(fact["text"] + " " + fact.get("role", ""))
            for t in tokens:
                self.index.setdefault(t, set()).add(fact["id"])

    def _tokenize(self, text: str) -> List[str]:
        # 非常简易的中文分词：按字 + 常见词
        text = re.sub(r"[^\w\u4e00-\u9fff]", " ", text.lower())
        tokens = set()
        for word in text.split():
            if len(word) >= 2:
                tokens.add(word)
            for i in range(len(word)):
                tokens.add(word[i:i+2] if i+1 < len(word) else word[i])
        return list(tokens)

    def retrieve(self, query: str, top_k: int = 5) -> List[Dict]:
        q_tokens = self._tokenize(query)
        scores = {}
        for t in q_tokens:
            for fid in self.index.get(t, []):
                scores[fid] = scores.get(fid, 0) + 1
        ranked = sorted(scores.items(), key=lambda x: x[1], reverse=True)[:top_k]
        id_to_fact = {f["id"]: f for f in self.facts}
        return [id_to_fact[fid] for fid, _ in ranked if fid in id_to_fact]

    def ask(self, query: str) -> Dict[str, Any]:
        """回答必须带来源，无命中时返回「尚无记录」"""
        hits = self.retrieve(query, top_k=4)
        if not hits:
            return {
                "answer": "尚无记录。当前知识库未覆盖该问题，请转人工或补充事实。",
                "sources": [],
                "confidence": 0.0,
                "hits": []
            }

        # 拼接回答（MVP 模板，真实项目可接 LLM）
        snippets = []
        sources = []
        for h in hits:
            snippets.append(f"[{h['id']}] {h['text']}")
            sources.append(h["id"])

        answer = "根据现有事实：\n" + "\n".join(snippets)
        # 针对黑箱问题的特化回答
        if any(k in query for k in ["卡在", "催", "黑箱", "状态", "为什么"]):
            answer = (
                "当前报修单在「已派单」后进入状态黑箱（对应事实 f10、f01）。"
                "系统仅显示已派单，维修员是否接单、是否上门、配件是否齐全均不可见，"
                "这是学生反复催问的主要原因。建议通过异常认领机制明确责任人（f15、f23）。\n\n"
                + answer
            )

        confidence = min(0.95, 0.4 + 0.15 * len(hits))
        return {
            "answer": answer,
            "sources": sources,
            "confidence": round(confidence, 2),
            "hits": [{"id": h["id"], "role": h["role"]} for h in hits]
        }
