"""FAQ·상품·시세·뉴스·공시를 기능별 100문항으로 최종 회귀 평가합니다."""

import argparse
import csv
import json
import os
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI

from faq_agent import run_faq_agent
from orchestrator import fast_route_question, route_question
from src.services.product_catalog import resolve_etf_product


ROOT = Path(__file__).resolve().parent
PRODUCTS_PATH = ROOT / "data" / "source" / "etf_products.csv"
FAQ_PATH = ROOT / "data" / "source" / "FAQ.csv"
FAQ_EVALUATION_PATH = ROOT / "data" / "evaluation" / "faq_rag_questions.json"
RESULT_DIR = ROOT / "data" / "evaluation" / "results"

BRAND_TO_KOREAN = {
    "KODEX": "코덱스",
    "TIGER": "타이거",
    "ACE": "에이스",
    "RISE": "라이즈",
    "SOL": "쏠",
    "HANARO": "하나로",
}
BRAND_TYPOS = {
    "KODEX": "COXEX",
    "TIGER": "TIGRE",
    "ACE": "AEC",
    "RISE": "RSIE",
    "SOL": "S0L",
    "HANARO": "HANRAO",
}


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def korean_alias(name):
    for english, korean in BRAND_TO_KOREAN.items():
        if name.startswith(english):
            return korean + name[len(english):]
    return name


def typo_name(name):
    for brand, typo in BRAND_TYPOS.items():
        if name.startswith(brand):
            return typo + name[len(brand):]
    return name


def feature_cases(products, category, route, templates):
    cases = []
    for product in products:
        values = {
            "name": product["product_name"],
            "code": product["product_code"],
            "alias": korean_alias(product["product_name"]),
            "compact": product["product_name"].replace(" ", ""),
            "typo": typo_name(product["product_name"]),
        }
        for variant, template in enumerate(templates, start=1):
            cases.append({
                "id": f"{category[:2].upper()}{len(cases) + 1:03d}",
                "category": category,
                "question": template.format(**values),
                "expected_route": route,
                "expected_code": product["product_code"],
                "expected_product": product["product_name"],
                "variant": variant,
            })
    if len(cases) != 100:
        raise RuntimeError(f"{category} 평가 문항이 100개가 아닙니다: {len(cases)}")
    return cases


def build_faq_cases(faq_rows):
    cases = []
    for row in faq_rows:
        cases.append({
            "id": f"FQ{len(cases) + 1:03d}",
            "category": "FAQ",
            "question": row["question"],
            "expected_faq_ids": [row["faq_id"]],
        })

    rag_cases = json.loads(FAQ_EVALUATION_PATH.read_text(encoding="utf-8"))
    for row in rag_cases:
        if len(cases) >= 100:
            break
        if row.get("kind") != "positive":
            continue
        cases.append({
            "id": f"FQ{len(cases) + 1:03d}",
            "category": "FAQ",
            "question": row["query"],
            "expected_faq_ids": row["expected_faq_ids"],
        })

    if len(cases) != 100:
        raise RuntimeError(f"FAQ 평가 문항이 100개가 아닙니다: {len(cases)}")
    return cases


def build_cases():
    products = read_csv(PRODUCTS_PATH)
    faq_rows = read_csv(FAQ_PATH)
    cases = build_faq_cases(faq_rows)
    cases += feature_cases(products, "상품DB", "product", (
        "{name} 상품정보 알려줘",
        "{code}의 운용사와 기초지수를 알려줘",
        "{alias} 총보수랑 위험등급이 궁금해",
        "{compact} 상장일하고 구성종목 보여줘",
        "{typo} 상품 정보를 찾아줘",
    ))
    cases += feature_cases(products, "시세", "etf_price", (
        "{name} 최근 종가를 알려줘",
        "{code} NAV가 얼마야?",
        "{alias} 시세 좀 확인해줘",
        "{compact} 종가와 순자산가치를 같이 알려줘",
        "{typo} 최근 시세 조회해줘",
    ))
    cases += feature_cases(products, "뉴스", "news", (
        "{name} 최근 뉴스 알려줘",
        "{code} 관련 기사를 찾아줘",
        "{alias} 새 소식이 있어?",
        "{compact} 뉴스 좀 검색해봐",
        "{typo} 관련 최신 뉴스 보여줘",
    ))
    cases += feature_cases(products, "DART", "disclosure", (
        "{name} 관련 공시 알려줘",
        "{code} DART 공시를 찾아줘",
        "{alias} 투자설명서 공시가 있어?",
        "{compact} 최근 일괄신고서 보여줘",
        "{typo} 공시 조회해줘",
    ))
    return cases


def evaluate_faq(case):
    started = time.perf_counter()
    result = run_faq_agent(case["question"])
    actual_ids = [row.get("faq_id") for row in result.get("results", [])]
    expected_ids = case["expected_faq_ids"]
    retrieval_pass = bool(set(expected_ids).intersection(actual_ids))
    source_pass = bool(result.get("sources")) and all(
        source.get("source_url") for source in result.get("sources", [])
    )
    return {
        **case,
        "actual_route": "faq" if result.get("success") else "faq_error",
        "actual_product_codes": "",
        "actual_faq_ids": "|".join(item for item in actual_ids if item),
        "route_pass": bool(result.get("success")),
        "resolution_pass": retrieval_pass,
        "source_pass": source_pass,
        "overall_pass": bool(result.get("success")) and retrieval_pass and source_pass,
        "elapsed_seconds": round(time.perf_counter() - started, 4),
        "failure_reason": "" if retrieval_pass else "expected FAQ not in top results",
    }


def evaluate_feature(case, client):
    started = time.perf_counter()
    routed = fast_route_question(case["question"], include_product=True)
    if routed is None:
        routed = route_question(case["question"], client, include_product=True)
    actual_routes = routed.get("routes", [])
    route_pass = actual_routes == [case["expected_route"]]

    resolution = None
    actual_codes = []
    if routed.get("etf_name") and routed.get("etf_name") != "none":
        resolution = resolve_etf_product(
            routed["etf_name"],
            product_clues=routed.get("product_clues"),
        )
        if resolution.get("success"):
            actual_codes = [resolution["product"]["product_code"]]
        else:
            actual_codes = [
                candidate["product_code"]
                for candidate in resolution.get("candidates", [])
            ]
    resolution_pass = case["expected_code"] in actual_codes
    reasons = []
    if not route_pass:
        reasons.append("route")
    if not resolution_pass:
        reasons.append("product resolution")
    return {
        **case,
        "actual_route": "|".join(actual_routes),
        "actual_product_codes": "|".join(actual_codes),
        "actual_faq_ids": "",
        "route_pass": route_pass,
        "resolution_pass": resolution_pass,
        "source_pass": True,
        "overall_pass": route_pass and resolution_pass,
        "elapsed_seconds": round(time.perf_counter() - started, 4),
        "failure_reason": ", ".join(reasons),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--category", choices=["FAQ", "상품DB", "시세", "뉴스", "DART"])
    args = parser.parse_args()
    load_dotenv(ROOT / ".env")
    if not os.getenv("OPENAI_API_KEY"):
        raise RuntimeError(".env에서 OPENAI_API_KEY를 찾지 못했습니다.")

    cases = build_cases()
    if args.category:
        cases = [case for case in cases if case["category"] == args.category]

    rows = []
    with OpenAI(timeout=30, max_retries=1) as client:
        for index, case in enumerate(cases, start=1):
            row = evaluate_faq(case) if case["category"] == "FAQ" else evaluate_feature(case, client)
            rows.append(row)
            status = "PASS" if row["overall_pass"] else "FAIL"
            print(f"[{index:03d}/{len(cases):03d}] {case['id']} {status} {case['question']}")

    RESULT_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    detail_path = RESULT_DIR / f"final_feature_matrix_{stamp}.csv"
    fieldnames = list(rows[0].keys())
    with detail_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)

    counts = Counter(row["category"] for row in rows)
    passed = Counter(row["category"] for row in rows if row["overall_pass"])
    print("\n=== 기능별 100문항 최종 평가 ===")
    for category in counts:
        print(f"{category}: {passed[category]}/{counts[category]} ({passed[category] / counts[category]:.1%})")
    print(f"전체: {sum(passed.values())}/{len(rows)} ({sum(passed.values()) / len(rows):.1%})")
    print(f"상세 결과: {detail_path}")
    return 0 if all(row["overall_pass"] for row in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
