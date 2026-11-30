"""FAQ 75개를 바탕으로 이전 평가와 겹치지 않는 자연어 질문 200개를 생성합니다."""

import csv
import json
import os
import re
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI


ROOT = Path(__file__).resolve().parent
FAQ_PATH = ROOT / "data" / "source" / "FAQ.csv"
PREVIOUS_PATH = ROOT / "data" / "evaluation" / "faq_rag_questions.json"
OUTPUT_PATH = ROOT / "data" / "evaluation" / "extended_faq_200_questions.json"


def normalize(text):
    return re.sub(r"[^0-9a-z가-힣]+", "", str(text).casefold())


def load_rows():
    with FAQ_PATH.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def previous_questions(rows):
    questions = {normalize(row["question"]) for row in rows}
    if PREVIOUS_PATH.exists():
        questions.update(
            normalize(row["query"])
            for row in json.loads(PREVIOUS_PATH.read_text(encoding="utf-8"))
        )
    return questions


def generate_batch(client, rows):
    ids = [row["faq_id"] for row in rows]
    response = client.responses.create(
        model="gpt-5.4-mini",
        instructions=(
            "ETF FAQ 평가 질문을 만든다. 각 FAQ마다 의미가 같은 한국어 사용자 질문을 "
            "정확히 4개 작성한다. 원래 질문의 어순만 바꾸지 말고 다음 스타일을 섞는다: "
            "초보자의 구어체, 용어를 잘 모르는 설명형 질문, 짧은 검색형 질문, 실제 거래 "
            "상황을 담은 질문. 답변에 없는 조건·수치·상품명은 추가하지 않는다. 서로 다른 "
            "FAQ의 의미를 섞지 않는다. 원래 질문을 그대로 복사하지 않는다. faq_id는 입력에 "
            "있는 값만 사용하고 모든 faq_id를 한 번씩 반환한다."
        ),
        input=json.dumps([
            {
                "faq_id": row["faq_id"],
                "question": row["question"],
                "answer": row["answer"],
                "keywords": row["keywords"],
            }
            for row in rows
        ], ensure_ascii=False),
        text={
            "format": {
                "type": "json_schema",
                "name": "faq_paraphrases",
                "strict": True,
                "schema": {
                    "type": "object",
                    "properties": {
                        "items": {
                            "type": "array",
                            "minItems": len(rows),
                            "maxItems": len(rows),
                            "items": {
                                "type": "object",
                                "properties": {
                                    "faq_id": {"type": "string", "enum": ids},
                                    "questions": {
                                        "type": "array",
                                        "minItems": 4,
                                        "maxItems": 4,
                                        "items": {"type": "string"},
                                    },
                                },
                                "required": ["faq_id", "questions"],
                                "additionalProperties": False,
                            },
                        },
                    },
                    "required": ["items"],
                    "additionalProperties": False,
                },
            },
        },
        max_output_tokens=5000,
        store=False,
    )
    return json.loads(response.output_text)["items"]


def main():
    load_dotenv(ROOT / ".env")
    if not os.getenv("OPENAI_API_KEY"):
        raise RuntimeError(".env에서 OPENAI_API_KEY를 찾지 못했습니다.")

    rows = load_rows()
    excluded = previous_questions(rows)
    generated = []
    seen = set(excluded)
    with OpenAI(timeout=90, max_retries=2) as client:
        for start in range(0, len(rows), 15):
            batch_rows = rows[start:start + 15]
            batch = generate_batch(client, batch_rows)
            expected = {row["faq_id"] for row in batch_rows}
            actual = {row["faq_id"] for row in batch}
            if actual != expected:
                raise RuntimeError(f"FAQ ID 누락 또는 중복: expected={expected}, actual={actual}")
            for item in batch:
                for question in item["questions"]:
                    key = normalize(question)
                    if not key or key in seen:
                        continue
                    seen.add(key)
                    generated.append({
                        "id": f"XF{len(generated) + 1:03d}",
                        "question": question.strip(),
                        "expected_faq_ids": [item["faq_id"]],
                    })

    if len(generated) < 200:
        raise RuntimeError(f"중복 제거 후 질문이 200개보다 적습니다: {len(generated)}")
    selected = generated[:200]
    OUTPUT_PATH.write_text(
        json.dumps(selected, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"generated={len(selected)}")
    print(f"output={OUTPUT_PATH}")
    print(f"overlap_with_previous={sum(normalize(row['question']) in excluded for row in selected)}")


if __name__ == "__main__":
    main()
