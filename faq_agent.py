"""FAQ lookup entry point for the team router."""

import csv
import json
import unicodedata
from pathlib import Path
from urllib.parse import urlsplit

from psycopg.rows import dict_row

from agent_tools import search_faq
from src.db.postgres import get_database_connection


_NO_RESULTS_MESSAGE = (
    "관련 FAQ 벡터가 없습니다. 임베딩 생성 여부를 확인하거나 질문을 구체적으로 입력해 주세요."
)
_UNAVAILABLE_MESSAGE = "지금은 FAQ를 검색할 수 없습니다. 잠시 후 다시 시도해 주세요."
_SEARCH_UNAVAILABLE_MESSAGE = (
    "FAQ 검색 서비스를 사용할 수 없습니다. PostgreSQL 실행 상태와 "
    ".env의 OpenAI·DB 설정을 확인해 주세요."
)
_SOURCE_FIELDS = ("faq_id", "source_name", "source_url", "source_date", "verified_at")
_FAQ_SOURCE_PATH = Path(__file__).resolve().parent / "data" / "source" / "FAQ.csv"

# High-confidence concept signatures used before vector search.  Each inner
# tuple is an OR group, while all groups in one signature must be present.
# More specific concepts intentionally precede broader ones (for example,
# iNAV and market-price/NAV differences precede the general NAV definition).
_FAQ_CONCEPT_SIGNATURES = (
    ("F008", (("inav", "실시간nav", "실시간추정nav", "추정순자산가치", "장중순자산가치"),)),
    ("F015", (("주문", "거래"), ("주문전", "전확인", "넣기전", "먼저보"))),
    ("F010", (("추적오차",),)),
    ("F010", (("기초지수",), ("수익률",), ("차이",))),
    ("F009", (("괴리율", "nav보다비싸", "nav보다싸"),)),
    ("F007", (("시장가격", "종가"), ("nav", "순자산가치"))),
    ("F007", (("가격",), ("nav",), ("다른", "차이", "왜"))),
    ("F007", (("가격",), ("거래소",), ("nav",))),
    ("F006", (("nav", "순자산가치", "자산에서부채와비용"),)),
    ("F004", (("기초지수",), ("기준", "뜻", "무엇", "뭐"))),
    ("F013", (("매수호가",), ("매도호가",), ("누구", "사람", "제시"))),
    ("F014", (("매수호가",), ("매도호가",))),
    ("F014", (("호가",), ("체결가격", "스프레드"))),
    ("F026", (("시장가",), ("지정가",))),
    ("F028", (("매도", "팔"), ("출금", "돈이안", "금액에아직"))),
    ("F031", (("연금", "irp"), ("레버리지", "인버스"))),
    ("F033", (("과표기준",),)),
    ("F035", (("분배락",), ("매수", "사면", "주문", "분배금"))),
    ("F036", (("분배금",), ("주가", "가격"), ("손익", "하락", "빠졌", "내려"))),
    ("F038", (("분배율",),)),
    ("F019", (("분배금",), ("항상", "같은금액", "매번", "지급여부"))),
    ("F020", (("구성종목", "자산구성내역"), ("어디", "확인", "보는법", "볼수"))),
    ("F042", (("만기매칭", "존속기한", "만기있는채권"),)),
    ("F043", (("ytm",),)),
    ("F044", (("원유",), ("선물",), ("현물", "현물가격"))),
    ("F048", (("레버리지",), ("제자리", "결국같", "원래자리"))),
    ("F050", (("커버드콜",), ("단점", "대가", "포기", "상승"))),
)


def list_faq_questions():
    """Read the current FAQ directory without invoking the embedding service."""
    with get_database_connection(row_factory=dict_row) as connection:
        connection.execute("SET LOCAL statement_timeout = '2s'")
        return connection.execute("""
            SELECT faq_id, category, question, keywords
            FROM faq
            ORDER BY faq_id
        """).fetchall()


def has_faq_evidence(row):
    answer, url = row.get("answer"), row.get("source_url")
    if not isinstance(answer, str) or not answer.strip() or not isinstance(url, str):
        return False
    try:
        source = urlsplit(url)
        return source.scheme in ("http", "https") and bool(source.hostname)
    except ValueError:
        return False


def _normalize_faq_text(value):
    return "".join(
        character
        for character in unicodedata.normalize("NFKC", value).casefold()
        if character.isalnum()
    )


def _find_concept_faq(normalized_question, rows):
    """Return one FAQ whose domain concept is unambiguous in the question."""
    by_id = {row.get("faq_id"): row for row in rows}
    for faq_id, required_groups in _FAQ_CONCEPT_SIGNATURES:
        if all(
            any(term in normalized_question for term in alternatives)
            for alternatives in required_groups
        ):
            row = by_id.get(faq_id)
            if row and has_faq_evidence(row):
                return row
    return None


def find_local_faq(question):
    """Return a high-confidence FAQ match from the bundled CSV, without API calls."""
    if not isinstance(question, str) or not question.strip():
        return None

    normalized_question = _normalize_faq_text(question)
    if not normalized_question:
        return None

    with _FAQ_SOURCE_PATH.open(encoding="utf-8-sig", newline="") as source:
        rows = list(csv.DictReader(source))

    exact_matches = []
    for row in rows:
        normalized_title = _normalize_faq_text(row.get("question", ""))
        if normalized_question == normalized_title or (
            len(normalized_title) >= 8 and normalized_title in normalized_question
        ):
            if has_faq_evidence(row):
                exact_matches.append(row)

    if len(exact_matches) == 1:
        return exact_matches[0]
    if exact_matches:
        return None

    concept_match = _find_concept_faq(normalized_question, rows)
    if concept_match:
        return concept_match

    scores = []
    for row in rows:
        keywords = [
            _normalize_faq_text(keyword)
            for keyword in (row.get("keywords") or "").split(";")
            if any(character.isspace() for character in keyword)
        ]
        matched = {
            keyword
            for keyword in keywords
            if len(keyword) >= 5
            and keyword in normalized_question
        }
        score = sum(len(keyword) for keyword in matched)
        if score and has_faq_evidence(row):
            scores.append((score, row))

    if not scores:
        return None

    best_score = max(score for score, _ in scores)
    best_matches = [row for score, row in scores if score == best_score]
    return best_matches[0] if best_score >= 4 and len(best_matches) == 1 else None


def faq_sources(results):
    return [
        {field: row[field] for field in _SOURCE_FIELDS if field in row}
        for row in results
    ]


def run_faq_agent(question: str) -> dict:
    """Look up the original user question and return FAQ rows and source metadata."""
    failure = {
        "success": False,
        "message": _UNAVAILABLE_MESSAGE,
        "results": [],
        "sources": [],
        "error_type": "faq_unavailable",
    }
    if not isinstance(question, str) or not 1 <= len(question.strip()) <= 1000:
        return dict(failure, message="질문을 1~1000자로 입력해 주세요.")

    local_match = find_local_faq(question)
    if local_match:
        return {
            "success": True,
            "message": "관련 FAQ를 찾았습니다.",
            "results": [local_match],
            "sources": faq_sources([local_match]),
        }

    try:
        payload = json.loads(search_faq.invoke({"user_question": question}))
    except Exception:
        return failure

    if not isinstance(payload, dict):
        return failure

    results = payload.get("results")
    if payload.get("success") is False and results == []:
        if payload.get("message") == _NO_RESULTS_MESSAGE:
            return dict(
                failure,
                message="관련 FAQ를 찾지 못했습니다.",
                error_type="faq_not_found",
            )
        if payload.get("error_code") == "FAQ_SEARCH_UNAVAILABLE":
            return dict(failure, message=_SEARCH_UNAVAILABLE_MESSAGE)
        return failure

    if (
        payload.get("success") is not True
        or not isinstance(results, list)
        or not results
        or not all(isinstance(row, dict) for row in results)
    ):
        return failure

    results = [row for row in results if has_faq_evidence(row)]
    if not results:
        return dict(failure, message="출처가 있는 FAQ 자료를 확인하지 못했습니다. 질문을 조금 더 구체적으로 적어 주세요.")

    return {
        "success": True,
        "message": "관련 FAQ를 찾았습니다.",
        "results": results,
        "sources": faq_sources(results),
    }
