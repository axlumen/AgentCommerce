"""数据一致性检查：商品目录、评测集相关 ID 与标准答案中的商品名对齐。"""

import json
import re
from pathlib import Path

from rag.evaluation import load_test_set

ROOT = Path(__file__).resolve().parents[1]
PRODUCTS_PATH = ROOT / "data" / "products.json"
TEST_SET_PATH = ROOT / "data" / "test_set.json"

REQUIRED_PRODUCT_FIELDS = {
    "id",
    "name",
    "description",
    "price",
    "stock",
    "category_id",
    "brand",
    "specs",
    "is_on_sale",
}

# 评测集答案中可能出现的商品全名与简称；按长度降序匹配并遮蔽，避免 "iPhone 15" 误命中 "iPhone 15 Pro Max"
PRODUCT_ALIASES: dict[int, list[str]] = {
    1: ["小米 14"],
    2: ["Redmi K70"],
    3: ["realme GT Neo5", "GT Neo5"],
    4: ["华为 Mate 60 Pro", "Mate 60 Pro"],
    5: ["华为 P60", "P60"],
    6: ["华为 Nova 12", "Nova 12"],
    7: ["iPhone 15 Pro Max"],
    8: ["iPhone 15"],
    9: ["三星 Galaxy S24 Ultra", "Galaxy S24 Ultra"],
    10: ["联想小新 Pro 16", "小新 Pro 16"],
    11: ["MacBook Air"],
    12: ["荣耀 MagicBook X 16", "MagicBook X 16"],
    13: ["联想拯救者 Y9000P", "拯救者 Y9000P"],
    14: ["华硕天选 4", "天选 4"],
    15: ["iPad 10"],
    16: ["华为 MatePad 11.5", "MatePad 11.5"],
    20: ["AirPods Pro 2"],
    21: ["索尼 WF-1000XM5", "WF-1000XM5"],
    22: ["华为 FreeBuds Pro 3", "FreeBuds Pro 3"],
    30: ["Apple Watch Series 9"],
    31: ["华为 Watch GT 4", "Watch GT 4"],
    32: ["三星 Galaxy Watch 6", "Galaxy Watch 6"],
}


def _normalize(text: str) -> str:
    """归一化：去空白、转小写，使 "小米14" 与 "小米 14" 等价。"""
    return re.sub(r"\s+", "", text).lower()


def _load_products() -> list[dict]:
    with PRODUCTS_PATH.open("r", encoding="utf-8") as f:
        return json.load(f)


def _mentioned_product_ids(answer: str) -> set[int]:
    """找出标准答案中出现过的商品 ID（长别名优先，命中后遮蔽）。"""
    haystack = _normalize(answer)
    aliases = sorted(
        ((_normalize(alias), pid) for pid, names in PRODUCT_ALIASES.items() for alias in names),
        key=lambda item: len(item[0]),
        reverse=True,
    )
    found: set[int] = set()
    for alias, pid in aliases:
        if alias in haystack:
            found.add(pid)
            haystack = haystack.replace(alias, " " * len(alias))
    return found


def test_products_catalog_schema():
    products = _load_products()
    assert len(products) == 22, f"expected 22 products, got {len(products)}"

    ids = [p["id"] for p in products]
    assert len(set(ids)) == len(ids), "duplicate product id in products.json"

    for product in products:
        missing = REQUIRED_PRODUCT_FIELDS - set(product)
        assert not missing, f"product {product.get('id')} missing fields: {missing}"
        assert product["price"] >= 0, f"product {product['id']} has negative price"
        assert product["stock"] >= 0, f"product {product['id']} has negative stock"


def test_test_set_relevant_ids_exist():
    products = _load_products()
    product_ids = {p["id"] for p in products}
    cases = load_test_set(str(TEST_SET_PATH))

    assert len(cases) == 50, f"expected 50 test cases, got {len(cases)}"
    case_ids = [c.id for c in cases]
    assert len(set(case_ids)) == len(case_ids), "duplicate case id in test_set.json"

    unknown = {
        (c.id, pid)
        for c in cases
        for pid in c.relevant_product_ids
        if pid not in product_ids
    }
    assert not unknown, f"relevant_product_ids not in products.json: {sorted(unknown)}"


def test_standard_answer_names_match_relevant_ids():
    cases = load_test_set(str(TEST_SET_PATH))
    mismatches = []
    for case in cases:
        mentioned = _mentioned_product_ids(case.standard_answer)
        unexpected = mentioned - set(case.relevant_product_ids)
        if unexpected:
            mismatches.append((case.id, sorted(unexpected), case.relevant_product_ids, case.standard_answer))

    assert not mismatches, "standard_answer mentions products outside relevant_product_ids:\n" + "\n".join(
        f"  case {cid}: unexpected={unexpected}, relevant={relevant}, answer={answer}"
        for cid, unexpected, relevant, answer in mismatches
    )
