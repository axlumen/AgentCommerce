# AgentCommerce — 商品 RAG 混合检索实验

**一句话定位**：一个商品 RAG 混合检索实验——22 个商品、50 题标注评测集，BM25 + 向量混合检索，带完整的单变量消融对比。

## 核心结果

50 题，Recall/MRR 为全体题目的平均值，延迟为单题平均检索耗时（报告：`reports/eval-2026-12-26-round4-rerank-text.json`）。

| 配置 | Recall@5 | Recall@10 | MRR | 平均延迟 |
|---|---|---|---|---|
| bm25 | 0.8333 | 0.9100 | 0.7505 | 0.1 ms |
| **hybrid（BM25 + 向量）** | **0.8967** | **0.9433** | **0.8273** | **151.3 ms** |
| hybrid+rerank | 0.8933 | 0.9400 | 0.8233 | 1204.8 ms |

**生产配置选 hybrid**：它的 Recall@5（0.8967）和 MRR（0.8273）都高于 hybrid+rerank（0.8933 / 0.8233），而后者用的 `cross-encoder/ms-marco-MiniLM-L6-v2` 是英文模型，对中文查询无实质增益，延迟却是 hybrid 的约 8 倍（1204.8 ms vs 151.3 ms）。

## 优化历程（每轮只改一个变量，指标为 Recall@5）

| 轮次 | 单变量改动 | bm25 | hybrid | hybrid+rerank | 报告 |
|---|---|---|---|---|---|
| 基线 | 初始索引 | 0.6233 | 0.8900 | — | `reports/eval-2026-12-26.json` |
| 轮1 | BM25 索引文本补品类词（1 手机 / 2 电脑 / 3 平板 / 4 耳机 / 5 手表） | 0.8033 | 0.8800 | — | `reports/eval-2026-12-26-round1-categories.json` |
| 轮2 | 新增通用属性同义词表 `data/synonyms.json` | 0.8333 | 0.8967 | — | `reports/eval-2026-12-26-round2-synonyms.json` |
| 轮3 | 重排输入用「商品ID:数字」做消融 | 0.8333 | 0.8967 | 0.8367 | `reports/eval-2026-12-26-round3-rerank.json` |
| 轮4 | 重排输入改为真实商品文本（商品名 + 品类 + 描述） | 0.8333 | 0.8967 | 0.8933 | `reports/eval-2026-12-26-round4-rerank-text.json` |

bm25 的提升主要来自补品类词（0.6233 → 0.8033）与同义词扩展（→ 0.8333）；重排两次消融均未超过 hybrid，轮4 只是消除了「ID 文本导致的乱排」。所有历史报告都保留在 `reports/`，可直接复查。

## 怎么跑

依赖：`jieba`、`faiss-cpu`、`numpy`、`openai`、`sentence-transformers`、`python-dotenv`；检查用 `pytest`、`ruff`。

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# Linux/macOS: source .venv/bin/activate
pip install jieba faiss-cpu numpy openai sentence-transformers python-dotenv pytest ruff

python scripts/run_eval.py
ruff check .
pytest
```

`scripts/run_eval.py` 默认运行 bm25 / hybrid / hybrid+rerank 三套配置，按 `data/products.json` 在内存中建索引（不覆盖 `data/faiss_index.bin`），逐题检索 50 题，输出 `reports/eval-<日期>.json`，包含各配置指标和每题 top5、相关 ID、是否命中。

- **向量部分需要 DashScope API key**：在 `.env` 中配置 `DASHSCOPE_API_KEY`（模型与端点见 `config.py`，本项目实测为 `text-embedding-v3`），否则 hybrid 与 hybrid+rerank 无法生成 query embedding。
- **BM25 部分可完全离线跑**：没有 API key 时，把 `scripts/run_eval.py` 中的 `CONFIGS` 临时改为 `("bm25",)` 即可。
- **hybrid+rerank 需要本地权重**：首次运行会下载 `cross-encoder/ms-marco-MiniLM-L6-v2` 到 HuggingFace 缓存；不跑该配置则不需要。

## 数据说明

- `data/products.json`：22 个商品（ID 1–16、20–22、30–32），字段对齐 `models/product.py` 与 `rag/retriever.py`（id、name、description、price、stock、category_id、brand、specs、is_on_sale）。
- `data/test_set.json`：50 题标注评测集，含 `standard_answer`、`relevant_product_ids`、`intent`、`category`；加载函数复用 `rag/evaluation.py` 的 `load_test_set`。
- 评测集做过一致性修正：6 处标准答案（case 4/5/8/10/11/43）对齐到商品目录，未改题目和相关 ID。
- `tests/test_data_consistency.py` 守门：校验 22 个商品 ID 唯一且字段齐全、评测集相关 ID 存在、标准答案中出现的商品名（含简称）不串到非相关 ID。当前 `pytest` 为 **5 passed, 1 warning**（warning 来自 anyio 插件的 pytest 10 弃用提示）。

## 已知局限

1. **分词复合词**：jieba 会把「电脑屏幕」「手机信号」切成一个词，按精确 token 匹配的同义词表无法命中，导致 id 31、45 的 BM25 结果为空。
2. **场景型查询无属性词**：如 id 37「有什么适合送女朋友的礼物？」，题目与商品描述中都没有可对齐的属性词，bm25 和 hybrid 均未命中。
3. **负样本按 0 分计入**：id 24「手机壳有卖吗？」相关 ID 为空，Recall@5 恒为 0，拉低整体分数；这是评测集设计如此，不是检索故障。
4. **数据规模小**：22 个商品、50 题，指标只反映这个小样本上的表现，不代表大规模商品库。
5. **rerank 模型语言不匹配**：`ms-marco-MiniLM-L6-v2` 是英文模型，喂中文商品文本仍无有效排序增益，需换成中文重排模型才可能体现价值。

## 项目演进

本项目由电商学习项目收缩而来：已删除缺少真实数据支撑的用户认证、购物车、订单、Agent、缓存、监控与前端，只保留可验证的商品检索与评测线；`main.py` 是待重写的历史残留，不作为运行入口，完整旧版保存在 `archive-full` 分支。
