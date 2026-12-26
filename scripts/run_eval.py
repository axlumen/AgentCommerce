"""评测入口：用 data/products.json 与 data/test_set.json 跑真实检索指标。

只测量、不调参：所有检索参数沿用 config.py 与 rag/ 现有实现，
索引只构建在内存中（不写 data/faiss_index.bin）。
"""

import json
import sys
import time
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import rag.bm25
import rag.vector_store
from config import RAG_BM25_B, RAG_BM25_K1
from rag.bm25 import BM25Index
from rag.evaluation import load_test_set, recall_at_k
from rag.retriever import get_retriever
from rag.vector_store import VectorStore

PRODUCTS_PATH = ROOT / "data" / "products.json"
TEST_SET_PATH = ROOT / "data" / "test_set.json"
REPORTS_DIR = ROOT / "reports"

# 只测量现有实现；hybrid+rerank 因本地未缓存 CrossEncoder 权重而跳过（不下载权重）
CONFIGS = ("bm25", "hybrid")
SKIPPED_CONFIGS = {
    "hybrid+rerank": (
        "cross-encoder/ms-marco-MiniLM-L6-v2 weights not cached locally; "
        "downloading model weights is disallowed in this phase"
    )
}


def _mrr(retrieved_ids: list[int], relevant_ids: list[int]) -> float:
    """MRR：第一个命中相关商品位置的倒数；未命中为 0。rag/evaluation.py 未提供该函数。"""
    relevant = set(relevant_ids)
    for rank, pid in enumerate(retrieved_ids, start=1):
        if pid in relevant:
            return 1.0 / rank
    return 0.0


def _load_products() -> list[dict]:
    with PRODUCTS_PATH.open("r", encoding="utf-8") as f:
        return json.load(f)


def _build_memory_indexes(products: list[dict], need_vector: bool) -> None:
    """构建内存索引并注入 rag 单例，避免 HybridRetriever.build_index 写盘覆盖现有索引文件。"""
    bm25 = BM25Index(k1=RAG_BM25_K1, b=RAG_BM25_B)
    bm25.build_index(products)
    rag.bm25._bm25_index = bm25

    if need_vector:
        vector_store = VectorStore()
        vector_store.build_index(products)
        rag.vector_store._vector_store = vector_store


def _run_config(config_name: str, test_cases) -> dict:
    retriever = get_retriever()
    retriever._bm25_available = True
    retriever._vector_available = config_name == "hybrid"
    retriever._reranker_available = False
    retriever._vector_fail_count = 0

    per_query = []
    recall_5_values = []
    recall_10_values = []
    mrr_values = []
    latency_values = []

    for case in test_cases:
        start = time.perf_counter()
        results = retriever.search(case.question, top_k=10)
        latency_ms = (time.perf_counter() - start) * 1000

        retrieved = [r.product_id for r in results]
        top5 = retrieved[:5]
        relevant = case.relevant_product_ids
        r5 = recall_at_k(retrieved, relevant, 5)
        r10 = recall_at_k(retrieved, relevant, 10)
        mrr = _mrr(retrieved, relevant)

        recall_5_values.append(r5)
        recall_10_values.append(r10)
        mrr_values.append(mrr)
        latency_values.append(latency_ms)

        per_query.append({
            "id": case.id,
            "question": case.question,
            "category": case.category,
            "intent": case.intent,
            "relevant_product_ids": relevant,
            "top5_ids": top5,
            "top10_ids": retrieved,
            "hit_at_5": r5 > 0,
            "hit_at_10": r10 > 0,
            "recall_at_5": r5,
            "mrr": mrr,
            "latency_ms": round(latency_ms, 2),
        })

    n = len(test_cases)
    metrics = {
        "recall_at_5": round(sum(recall_5_values) / n, 4),
        "recall_at_10": round(sum(recall_10_values) / n, 4),
        "mrr": round(sum(mrr_values) / n, 4),
        "avg_latency_ms": round(sum(latency_values) / n, 2),
    }
    return {"metrics": metrics, "per_query": per_query}


def main() -> None:
    products = _load_products()
    test_cases = load_test_set(str(TEST_SET_PATH))
    _build_memory_indexes(products, need_vector="hybrid" in CONFIGS)

    report = {
        "date": date.today().isoformat(),
        "products_count": len(products),
        "test_set_size": len(test_cases),
        "configs": {},
        "skipped_configs": SKIPPED_CONFIGS,
    }

    for config_name in CONFIGS:
        report["configs"][config_name] = _run_config(config_name, test_cases)
        m = report["configs"][config_name]["metrics"]
        print(
            f"{config_name:8s} Recall@5={m['recall_at_5']:.4f} "
            f"Recall@10={m['recall_at_10']:.4f} MRR={m['mrr']:.4f} "
            f"avg_latency={m['avg_latency_ms']:.1f}ms"
        )

    REPORTS_DIR.mkdir(exist_ok=True)
    output_path = REPORTS_DIR / f"eval-{report['date']}.json"
    with output_path.open("w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(f"Report saved to {output_path}")


if __name__ == "__main__":
    main()
