import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from app.models import SourceItem

TOKEN_RE = re.compile(r"[а-яіїєґa-z0-9]{2,}", re.IGNORECASE)


@dataclass
class KnowledgeChunk:
    doc_id: str
    title: str
    text: str
    vector: dict[str, float]
    norm: float


def _extract_features(text: str) -> Counter[str]:
    words = [w.lower() for w in TOKEN_RE.findall(text)]
    features: Counter[str] = Counter()
    for w in words:
        stem = w[:5] if len(w) > 5 else w
        features[f"w:{stem}"] += 2.0
        padded = f"<{w}>"
        for i in range(len(padded) - 2):
            features[f"g:{padded[i:i+3]}"] += 0.5
    return features


class ClinicKnowledgeBase:
    def __init__(self, kb_dir: str = "kb") -> None:
        self.kb_dir = Path(kb_dir)
        self.chunks: list[KnowledgeChunk] = []
        self.idf: dict[str, float] = {}
        self.ready: bool = False
        self.load()

    def load(self) -> None:
        if not self.kb_dir.exists():
            self.chunks = []
            self.ready = False
            return

        raw_chunks: list[tuple[str, str, str, Counter[str]]] = []
        doc_freq: Counter[str] = Counter()

        for md_file in sorted(self.kb_dir.glob("*.md")):
            content = md_file.read_text(encoding="utf-8")
            sections = re.split(r"(?m)^##\s+", content)
            for idx, section in enumerate(sections):
                cleaned = section.strip()
                if not cleaned:
                    continue
                lines = cleaned.splitlines()
                title = lines[0].strip()
                body = " ".join(line.strip() for line in lines[1:] if line.strip())
                if not body:
                    continue
                doc_id = f"{md_file.stem}#s{idx}"
                feats = _extract_features(f"{title}. {body}")
                raw_chunks.append((doc_id, title, body, feats))
                for term in feats:
                    doc_freq[term] += 1

        total_docs = len(raw_chunks)
        if total_docs == 0:
            self.chunks = []
            self.ready = False
            return

        self.idf = {
            term: math.log((total_docs + 1) / (df + 1)) + 1.0
            for term, df in doc_freq.items()
        }

        built: list[KnowledgeChunk] = []
        for doc_id, title, body, feats in raw_chunks:
            vec = {t: tf * self.idf.get(t, 1.0) for t, tf in feats.items()}
            norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
            built.append(KnowledgeChunk(doc_id=doc_id, title=title, text=body, vector=vec, norm=norm))

        self.chunks = built
        self.ready = True

    def search(self, query: str, top_k: int = 3, min_score: float = 0.08) -> list[SourceItem]:
        if not self.ready or not query.strip():
            return []

        q_feats = _extract_features(query)
        q_vec = {t: tf * self.idf.get(t, 0.0) for t, tf in q_feats.items() if t in self.idf}
        q_norm = math.sqrt(sum(v * v for v in q_vec.values()))
        if q_norm == 0:
            return []

        scored: list[tuple[float, KnowledgeChunk]] = []
        for chunk in self.chunks:
            dot = sum(val * chunk.vector.get(term, 0.0) for term, val in q_vec.items())
            score = dot / (q_norm * chunk.norm)
            if score >= min_score:
                scored.append((score, chunk))

        scored.sort(key=lambda item: item[0], reverse=True)
        results: list[SourceItem] = []
        for _, chunk in scored[:top_k]:
            snippet = chunk.text if len(chunk.text) <= 220 else chunk.text[:217].rstrip() + "..."
            results.append(SourceItem(doc_id=chunk.doc_id, title=chunk.title, snippet=snippet))
        return results