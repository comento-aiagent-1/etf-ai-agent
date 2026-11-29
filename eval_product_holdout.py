"""상품명 확정 독립 검증: eval_product_search.py의 34문항에 없던 새 질문 32개.

기준값을 정할 때 쓰지 않은 질문으로, 처음 보는 표현에서도 맞는 상품을 찾는지 확인합니다.
DB 없이 data/source/etf_products.csv만 사용합니다.

    py eval_product_holdout.py

판정 기준
- 상품이 정해진 질문: 그 상품으로 연결되면 정답 (확인 요청도 허용한 경우 표시)
- "확인" 허용 질문: 추측하지 않고 사용자에게 확인을 요청하면 정답
- DB에 없는 상품: 다른 상품으로 연결하지 않으면 정답 (확인 요청 또는 없음)
- 잘못 연결: 정답이 아닌 상품으로 연결한 경우 (가장 위험한 실수)
"""
import csv
from pathlib import Path

from src.services.product_catalog import match_products

BASE_DIR = Path(__file__).resolve().parent
ASK, NONE = "확인", "없음"
products = [{k: r[k] for k in ("product_code", "product_name", "asset_manager")}
            for r in csv.DictReader(open(BASE_DIR / "data" / "source" / "etf_products.csv", encoding="utf-8-sig"))]
# (분류, 질문, 허용되는 결과들)
CASES = [
    ("띄어쓰기·표기", "kodex 200", {"069500"}),
    ("띄어쓰기·표기", "TIGER 미국 S&P 500", {"360750"}),
    ("띄어쓰기·표기", "ACE 미국 S&P500", {"360200"}),
    ("띄어쓰기·표기", "SOL 미국 S&P 500", {"433330"}),
    ("띄어쓰기·표기", "TIGER 미국나스닥 100", {"133690"}),
    ("띄어쓰기·표기", "HANARO200", {"293180"}),
    ("한글 브랜드", "라이즈 200", {"148020"}),
    ("한글 브랜드", "에이스 KRX 금현물", {"411060"}),
    ("부분 표현", "ACE 금현물", {"411060"}),
    ("부분 표현", "KRX금현물", {"411060"}),
    ("부분 표현", "KODEX 인도Nifty미드캡", {"0000H0"}),
    ("부분 표현", "ACE 일본Nikkei225", {"238720"}),
    ("부분 표현", "ACE 베트남VN30", {"245710"}),
    ("부분 표현", "ACE 빅테크 TOP7", {"465580", ASK}),
    ("부분 표현", "ACE 미국배당 다우존", {"402970", ASK}),
    ("영문 오타", "KODEKS 200", {"069500"}),
    ("영문 오타", "TIEGR 미국S&P500", {"360750"}),
    ("영문 오타", "HANAR 200", {"293180"}),
    ("영문 오타", "ACE 미국나스닥1OO", {"367380", ASK}),
    ("숫자 오타", "TIGER 미국나스닥10", {"133690", ASK}),
    ("모호한 표현", "S&P 500 ETF", {ASK}),
    ("모호한 표현", "미국나스닥100", {ASK}),
    ("모호한 표현", "에이스 반도체", {ASK, "446770"}),
    ("DB에 없는 상품", "KODEX 미국S&P500", {ASK, NONE}),
    ("DB에 없는 상품", "코덱스200선물", {ASK, NONE}),
    ("DB에 없는 상품", "KODEX 코스닥150", {ASK, NONE}),
    ("DB에 없는 상품", "TIGER 2차전지테마", {ASK, NONE}),
    ("DB에 없는 상품", "ACE 테슬라밸류체인액티브", {ASK, NONE}),
    ("DB에 없는 상품", "SOL 조선TOP3플러스", {ASK, NONE}),
    ("DB에 없는 상품", "360751", {NONE}),
    ("DB에 없는 상품", "애플", {NONE}),
    ("DB에 없는 상품", "KODEX 레버리지2X", {ASK, NONE}),
]


def main():
    correct = wrong_link = 0
    for category, query, allowed in CASES:
        result = match_products(query, products)
        if result["success"]:
            got = result["product"]["product_code"]
            shown = f"연결 {result['product']['product_name']}"
        elif result.get("error_type") == "ambiguous_product":
            got = ASK
            shown = "확인 요청: " + ", ".join(
                item["product_name"] for item in result.get("candidates", [])
            )
        else:
            got, shown = NONE, "없음"
        good = got in allowed
        correct += good
        if result["success"] and not good:
            wrong_link += 1
        print(f"{'O' if good else 'X'} [{category}] {query} → {shown}")
    print(f"\n결과: {correct}/{len(CASES)} 정답, 잘못된 상품으로 연결 {wrong_link}건")


if __name__ == "__main__":
    main()
