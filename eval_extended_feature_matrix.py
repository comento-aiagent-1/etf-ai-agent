"""이전 500문항과 겹치지 않는 기능별 200문항, 총 1,000문항을 평가합니다."""

import argparse
import csv
import json
import os
import re
from collections import Counter
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI

from eval_final_feature_matrix import (
    ROOT,
    PRODUCTS_PATH,
    RESULT_DIR,
    build_cases as build_previous_cases,
    evaluate_faq,
    evaluate_feature,
    korean_alias,
    read_csv,
    typo_name,
)


FAQ_DATASET = ROOT / "data" / "evaluation" / "extended_faq_200_questions.json"


def normalize(text):
    return re.sub(r"[^0-9a-z가-힣]+", "", str(text).casefold())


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
                "id": f"X{category[:2].upper()}{len(cases) + 1:03d}",
                "category": category,
                "question": template.format(**values),
                "expected_route": route,
                "expected_code": product["product_code"],
                "expected_product": product["product_name"],
                "variant": variant,
            })
    if len(cases) != 200:
        raise RuntimeError(f"{category} 평가 문항이 200개가 아닙니다: {len(cases)}")
    return cases


def build_cases():
    products = read_csv(PRODUCTS_PATH)
    faq_cases = json.loads(FAQ_DATASET.read_text(encoding="utf-8"))
    cases = [
        {
            "id": row["id"],
            "category": "FAQ",
            "question": row["question"],
            "expected_faq_ids": row["expected_faq_ids"],
        }
        for row in faq_cases
    ]
    cases += feature_cases(products, "상품DB", "product", (
        "{name}은 어느 운용사가 관리하는 ETF야?",
        "{name}이 따라가는 지수와 자산 유형을 설명해줘",
        "{code} 위험등급이랑 처음 상장된 날짜가 궁금해",
        "{name} 상위 보유 종목과 보유 기준일을 확인해줘",
        "{alias} 투자자가 부담하는 총보수는 몇 퍼센트야?",
        "종목번호 {code}의 정식 상품명과 운용사를 찾아줘",
        "내가 말한 {alias}, 어떤 자산에 투자하는 상품인지 알려줄래?",
        "띄어쓰기 없이 {compact}이라고 썼는데 상품 세부정보 보여줘",
        "철자를 잘못 쓴 것 같은데 {typo} 기초지수가 뭐야?",
        "{name}의 코드·운용사·상장일을 한꺼번에 정리해줘",
    ))
    cases += feature_cases(products, "시세", "etf_price", (
        "{name} 가장 최근 거래일의 마감 가격은 얼마야?",
        "{name} 1좌당 순자산가치를 확인하고 싶어",
        "종목코드 {code}의 최신 가격 자료를 조회해줘",
        "{alias} 어제 기준으로 확인 가능한 종가가 얼마였어?",
        "{code}의 종가와 NAV 수치를 나란히 보여줘",
        "{name} 실시간 말고 공공데이터의 최근 시세 알려줘",
        "{compact} 가격 데이터 기준일도 같이 말해줘",
        "오타일 수 있는데 {typo} 마감가 찾아줄래?",
        "{name} 시장에서 끝난 가격과 NAV를 확인해줘",
        "지금 확인 가능한 {name}의 최근 종가 정보 부탁해",
    ))
    cases += feature_cases(products, "뉴스", "news", (
        "{name}에 관해 최근 보도된 내용을 찾아줘",
        "지난 일주일 동안 {name} 관련 뉴스가 있었어?",
        "종목코드 {code}로 나온 최신 기사 목록 보여줘",
        "{alias} 관련해서 새로 나온 소식만 정리해줘",
        "요즘 {name}이 언론에 어떻게 보도됐는지 궁금해",
        "{compact} 뉴스 검색 기간과 기사 제목을 알려줘",
        "{name}과 직접 관련된 기사 링크가 필요해",
        "철자가 {typo}인데 이 상품 최신 보도 찾아줘",
        "{code} ETF에 무슨 이슈가 있었는지 뉴스로 확인해줘",
        "{name} 최근 소식의 언론사와 날짜도 같이 보여줘",
    ))
    cases += feature_cases(products, "DART", "disclosure", (
        "{name} 운용사가 최근 제출한 공시를 확인해줘",
        "종목코드 {code}와 관련된 DART 문서가 있어?",
        "{alias} 투자설명서가 언제 올라왔는지 알려줘",
        "{name}의 정정 공시나 일괄신고서를 찾아줘",
        "{compact} 공시 검색 기간과 문서 제목을 보여줘",
        "{name} 관련 전자공시 원문 링크가 필요해",
        "{code} ETF의 최신 신고 내용을 조회해줘",
        "오타로 {typo}라고 썼는데 공시 자료 찾아줄래?",
        "{name} 투자설명서 또는 정정 문서가 있는지 확인해줘",
        "{alias} 운용사 기준으로 최근 DART 결과를 정리해줘",
    ))

    previous = {normalize(case["question"]) for case in build_previous_cases()}
    current = [normalize(case["question"]) for case in cases]
    if len(current) != 1000 or len(set(current)) != 1000:
        raise RuntimeError("확장 평가 문항 내부에 중복이 있습니다.")
    overlap = previous.intersection(current)
    if overlap:
        raise RuntimeError(f"이전 평가와 {len(overlap)}개 문항이 겹칩니다.")
    return cases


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
            print(f"[{index:04d}/{len(cases):04d}] {case['id']} {status} {case['question']}")

    RESULT_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    detail_path = RESULT_DIR / f"extended_feature_matrix_{stamp}.csv"
    with detail_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()), extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)

    counts = Counter(row["category"] for row in rows)
    passed = Counter(row["category"] for row in rows if row["overall_pass"])
    print("\n=== 신규 기능별 200문항 확장 평가 ===")
    for category in counts:
        print(f"{category}: {passed[category]}/{counts[category]} ({passed[category] / counts[category]:.1%})")
    print(f"전체: {sum(passed.values())}/{len(rows)} ({sum(passed.values()) / len(rows):.1%})")
    print("이전 500문항과 중복: 0")
    print(f"상세 결과: {detail_path}")
    return 0 if all(row["overall_pass"] for row in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
