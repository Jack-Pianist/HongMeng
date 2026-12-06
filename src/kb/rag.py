"""
简易知识库：关键词检索 + 事实引用（MVP 版，后续可换向量检索）

用 3～4 字片段的逆文档频率打分，避免「维修」这类常见二字词把无关问题也匹配上。
红线、黑箱、口径等问题会额外召回对应事实，保证回答带来源，而不是套固定话术。
"""
import json
import math
import re
from pathlib import Path
from typing import Any, Dict, List

NO_RECORD = "尚无记录。当前知识库未覆盖该问题，请转人工或补充事实。"
BLACKBOX_PREFACE = (
    "这说明报修单在「已派单」之后进入了状态黑箱："
    "系统只显示已派单，维修员是否接单、是否上门、配件是否齐全都不可见，"
    "所以学生会反复催问。建议走异常认领，由接手人明确确认后责任才转移。"
)
BLACKBOX_CUES = ("催", "黑箱", "派单", "状态", "为什么")


class KnowledgeBase:
    def __init__(self, facts_path: Path, retrieval_path: Path = None):
        self.facts_path = Path(facts_path)
        self.facts: List[Dict] = []
        if self.facts_path.exists():
            with open(self.facts_path, "r", encoding="utf-8") as f:
                self.facts = json.load(f)
        self.by_id = {fact["id"]: fact for fact in self.facts}

        retrieval_path = retrieval_path or self.facts_path.parent / "retrieval.json"
        config = {}
        if Path(retrieval_path).exists():
            with open(retrieval_path, "r", encoding="utf-8") as f:
                config = json.load(f)
        self.min_score = float(config.get("min_score", 3.0))
        self.max_df = int(config.get("max_df", 8))
        self.top_k = int(config.get("top_k", 4))
        self.ngram_sizes = tuple(config.get("ngram_sizes", [3, 4]))
        self.intents = config.get("intents", [])

        self.df: Dict[str, int] = {}
        self.fact_grams: Dict[str, set] = {}
        for fact in self.facts:
            grams = set(self._ngrams(fact["text"]))
            self.fact_grams[fact["id"]] = grams
            for gram in grams:
                self.df[gram] = self.df.get(gram, 0) + 1
        self.n = len(self.facts)

    def _ngrams(self, text: str) -> List[str]:
        compact = re.sub(r"[^\w\u4e00-\u9fff]", "", text.lower())
        grams = []
        for seg in re.findall(r"[\u4e00-\u9fff]+", compact):
            for n in self.ngram_sizes:
                if len(seg) < n:
                    continue
                for i in range(len(seg) - n + 1):
                    grams.append(seg[i : i + n])
        return grams

    def _score_query(self, query: str) -> Dict[str, float]:
        q_grams = set(self._ngrams(query))
        scores: Dict[str, float] = {}
        for fact in self.facts:
            shared = q_grams & self.fact_grams.get(fact["id"], set())
            score = 0.0
            for gram in shared:
                if self.df.get(gram, 0) >= self.max_df:
                    continue
                idf = math.log((self.n + 1) / (self.df[gram] + 0.5))
                score += idf * (len(gram) - 1)
            if score > 0:
                scores[fact["id"]] = score

        for intent in self.intents:
            any_words = intent.get("any") or []
            all_words = intent.get("all") or []
            matched = False
            if any_words and any(word in query for word in any_words):
                matched = True
            if all_words and all(word in query for word in all_words):
                matched = True
            if not matched:
                continue
            for fact_id in intent.get("fact_ids", []):
                if fact_id in self.by_id:
                    scores[fact_id] = max(scores.get(fact_id, 0.0), self.min_score)
        return scores

    def retrieve(self, query: str, top_k: int = None) -> List[Dict]:
        limit = self.top_k if top_k is None else top_k
        scores = self._score_query(query)
        ranked = sorted(scores.items(), key=lambda item: (-round(item[1], 6), item[0]))
        hits = []
        for fact_id, score in ranked:
            if score + 1e-9 < self.min_score:
                continue
            hits.append(self.by_id[fact_id])
            if len(hits) >= limit:
                break
        return hits

    def ask(self, query: str) -> Dict[str, Any]:
        """回答必须带来源；没有足够匹配时返回「尚无记录」。"""
        hits = self.retrieve(query)
        if not hits:
            return {
                "answer": NO_RECORD,
                "sources": [],
                "confidence": 0.0,
                "hits": [],
            }

        snippets = [f"[{hit['id']}] {hit['text']}" for hit in hits]
        sources = [hit["id"] for hit in hits]
        answer = "根据现有事实：\n" + "\n".join(snippets)
        if self._needs_blackbox_preface(query, hits):
            answer = BLACKBOX_PREFACE + "\n\n" + answer

        confidence = min(0.95, 0.4 + 0.15 * len(hits))
        return {
            "answer": answer,
            "sources": sources,
            "confidence": round(confidence, 2),
            "hits": [{"id": hit["id"], "role": hit["role"]} for hit in hits],
        }

    def _needs_blackbox_preface(self, query: str, hits: List[Dict]) -> bool:
        ids = {hit["id"] for hit in hits}
        if not ids.intersection({"f10", "f01"}):
            return False
        return any(cue in query for cue in BLACKBOX_CUES)
