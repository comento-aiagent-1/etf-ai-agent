"""FAQ lookup entry point for the team router."""

import csv
import difflib
import json
import logging
import re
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
_FOLLOW_UP_STOP_WORDS = {
    "etf", "무엇", "무엇인가요", "무엇인가", "무슨", "어떤", "어떻게",
    "있나요", "인가요", "하나요", "하면", "하는", "대한", "관련", "알려",
    "주세요", "까요", "인가", "에서", "으로", "그리고", "또는", "상품",
}
_RELATED_CATEGORIES = {
    "기본개념": ("거래", "비용", "위험", "분배금"),
    "거래": ("비용", "가격정보"),
    "비용": ("거래", "위험"),
    "분배금": ("비용", "위험"),
    "가격정보": ("상품정보", "위험"),
    "상품정보": ("가격정보", "위험"),
    "위험": ("가격정보", "상품정보"),
}
_LEVEL_CATEGORY_ORDER = {
    "입문": ("기본개념", "거래", "비용", "분배금", "위험", "상품정보", "가격정보"),
    "초급": ("기본개념", "거래", "비용", "분배금", "위험", "상품정보", "가격정보"),
    "중급": ("가격정보", "상품정보", "위험", "비용", "거래", "기본개념", "분배금"),
    "고급": ("상품정보", "위험", "가격정보", "거래", "비용", "기본개념", "분배금"),
}
_FOLLOW_UP_TOOL_QUESTIONS = {
    "product": (
        "의 구성종목과 추종지수를 알려주세요.",
        "의 최근 종가와 NAV를 알려주세요.",
        "의 관련 공시를 확인해 주세요.",
        "의 최근 뉴스를 알려주세요.",
    ),
    "etf_price": ("의 상품정보와 총보수를 알려주세요.", "의 관련 공시를 확인해 주세요.", "의 최근 뉴스를 알려주세요."),
    "disclosure": ("의 상품정보와 총보수를 알려주세요.", "의 최근 종가와 NAV를 알려주세요.", "의 최근 뉴스를 알려주세요."),
    "news": ("의 상품정보와 총보수를 알려주세요.", "의 최근 종가와 NAV를 알려주세요.", "의 관련 공시를 확인해 주세요."),
}
logger = logging.getLogger(__name__)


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


def _follow_up_tokens(value):
    normalized = unicodedata.normalize("NFKC", str(value or "")).casefold()
    return {
        token
        for token in re.findall(r"[a-z0-9]+|[가-힣]{2,}", normalized)
        if token not in _FOLLOW_UP_STOP_WORDS and len(token) >= 2
    }


def _was_asked(question, asked_questions):
    normalized = _normalize_faq_text(question)
    if not normalized:
        return True
    for previous in asked_questions:
        previous_normalized = _normalize_faq_text(previous)
        if normalized == previous_normalized:
            return True
        if min(len(normalized), len(previous_normalized)) >= 8 and (
            difflib.SequenceMatcher(None, normalized, previous_normalized).ratio() >= 0.88
        ):
            return True
    return False


def _same_faq_topic(left, right):
    if not isinstance(left, dict) or not isinstance(right, dict):
        return False
    if left.get("category") != right.get("category"):
        return False

    def distinctive_keywords(row):
        return {
            _normalize_faq_text(keyword.strip())
            for keyword in str(row.get("keywords") or "").split(";")
            if len(_normalize_faq_text(keyword.strip())) >= 6
        }

    return bool(distinctive_keywords(left) & distinctive_keywords(right))


def is_follow_up_already_asked(question, conversation_history):
    """Keep previously selected recommendations from being submitted again."""
    asked_questions = [
        str(message.get("content") or "")
        for message in (conversation_history or [])
        if isinstance(message, dict) and message.get("role") == "user"
    ]
    return _was_asked(question, asked_questions)


def recommend_follow_up_questions(
    question,
    answer,
    knowledge_level,
    *,
    conversation_history=None,
    faq_results=None,
    available_routes=None,
    product_name=None,
    limit=4,
):
    """Rank verified FAQ questions and successful product-data follow-ups locally."""
    if not isinstance(question, str) or not question.strip() or not str(answer or "").strip():
        return []

    try:
        with _FAQ_SOURCE_PATH.open(encoding="utf-8-sig", newline="") as source:
            faq_rows = list(csv.DictReader(source))
    except (OSError, UnicodeError, csv.Error) as error:
        logger.warning("Follow-up FAQ source unavailable: %s", type(error).__name__)
        faq_rows = []

    retrieved_rows = [
        row for row in (faq_results or [])
        if isinstance(row, dict) and str(row.get("question") or "").strip()
    ]
    candidates = {}
    for row in faq_rows:
        candidate_question = str(row.get("question") or "").strip()
        if not candidate_question:
            continue
        key = _normalize_faq_text(candidate_question)
        if key and key not in candidates:
            candidates[key] = row

    asked_questions = [question]
    for message in conversation_history or []:
        if isinstance(message, dict) and message.get("role") == "user":
            asked_questions.append(str(message.get("content") or ""))
    asked_questions.extend(
        str(row.get("question") or "")
        for row in retrieved_rows
        if row.get("question")
    )
    already_covered_faq_rows = list(retrieved_rows)
    for row in faq_rows:
        if any(
            _was_asked(str(row.get("question") or ""), [asked_question])
            for asked_question in asked_questions
        ):
            already_covered_faq_rows.append(row)

    current_categories = {
        str(row.get("category") or "")
        for row in retrieved_rows
        if row.get("category")
    }
    recent_text = " ".join(
        str(message.get("content") or "")
        for message in (conversation_history or [])
        if isinstance(message, dict) and message.get("role") in {"user", "assistant"}
    )
    primary_tokens = _follow_up_tokens(f"{question} {answer}")
    recent_tokens = _follow_up_tokens(recent_text) - primary_tokens
    level_order = _LEVEL_CATEGORY_ORDER.get(knowledge_level, _LEVEL_CATEGORY_ORDER["입문"])

    ranked = []
    for candidate in candidates.values():
        candidate_question = str(candidate.get("question") or "").strip()
        if _was_asked(candidate_question, asked_questions):
            continue

        candidate_terms = _follow_up_tokens(
            " ".join(
                (
                    candidate_question,
                    str(candidate.get("keywords") or "").replace(";", " "),
                )
            )
        )
        primary_matches = candidate_terms & primary_tokens
        recent_matches = candidate_terms & recent_tokens
        category = str(candidate.get("category") or "")
        score = sum(min(len(term), 6) for term in primary_matches)
        score += 0.5 * sum(min(len(term), 6) for term in recent_matches)
        if category in current_categories:
            score += 4
        elif any(
            category in _RELATED_CATEGORIES.get(current_category, ())
            for current_category in current_categories
        ):
            score += 1.5

        if not score:
            continue
        category_rank = level_order.index(category) if category in level_order else len(level_order)
        score += (len(level_order) - category_rank) * 0.15
        ranked.append((score, category_rank, candidate_question))

    ranked.sort(key=lambda item: (-item[0], item[1], item[2]))
    recommendations = []

    if product_name and isinstance(available_routes, (set, list, tuple)):
        for route in ("product", "etf_price", "disclosure", "news"):
            if route not in available_routes:
                continue
            for suffix in _FOLLOW_UP_TOOL_QUESTIONS[route]:
                candidate_question = f"{product_name}{suffix}"
                if _was_asked(candidate_question, asked_questions):
                    continue
                normalized_candidate = _normalize_faq_text(candidate_question)
                if any(
                    difflib.SequenceMatcher(
                        None,
                        normalized_candidate,
                        _normalize_faq_text(existing),
                    ).ratio() >= 0.92
                    for existing in recommendations
                ):
                    continue
                recommendations.append(candidate_question)
                if len(recommendations) >= limit:
                    return recommendations

    category_counts = {}
    for _, _, candidate_question in ranked:
        if len(recommendations) >= limit:
            break
        candidate_row = candidates.get(_normalize_faq_text(candidate_question), {})
        category = str(candidate_row.get("category") or "")
        if current_categories and category_counts.get(category, 0) >= 2:
            continue
        if any(
            _same_faq_topic(candidate_row, covered_row)
            for covered_row in already_covered_faq_rows
            if _normalize_faq_text(candidate_question)
            != _normalize_faq_text(covered_row.get("question"))
        ):
            continue
        candidate_tokens = _follow_up_tokens(candidate_question)
        if any(
            difflib.SequenceMatcher(
                None,
                _normalize_faq_text(candidate_question),
                _normalize_faq_text(existing),
            ).ratio() >= 0.92
            or (
                len(candidate_tokens & _follow_up_tokens(existing)) >= 3
                and len(candidate_tokens & _follow_up_tokens(existing))
                / max(1, min(len(candidate_tokens), len(_follow_up_tokens(existing))))
                >= 0.8
            )
            for existing in recommendations
        ):
            continue
        recommendations.append(candidate_question)
        category_counts[category] = category_counts.get(category, 0) + 1

    return recommendations[:limit]


def is_exact_local_faq_question(question):
    """Return whether a follow-up button exactly names a verified local FAQ."""
    match = find_local_faq(question)
    return bool(
        match
        and _normalize_faq_text(question) == _normalize_faq_text(match.get("question", ""))
    )


def find_local_faq(question):
    """Return an exact, verified FAQ match from the bundled CSV, without API calls."""
    if not isinstance(question, str) or not question.strip():
        return None

    normalized_question = _normalize_faq_text(question)
    if not normalized_question:
        return None

    with _FAQ_SOURCE_PATH.open(encoding="utf-8-sig", newline="") as source:
        rows = list(csv.DictReader(source))

    exact_matches = [
        row
        for row in rows
        if normalized_question == _normalize_faq_text(row.get("question", ""))
        and has_faq_evidence(row)
    ]
    return exact_matches[0] if len(exact_matches) == 1 else None


def faq_sources(results):
    return [
        {field: row[field] for field in _SOURCE_FIELDS if field in row}
        for row in results
    ]


def run_faq_agent(question: str) -> dict:
    """Look up the original user question and return FAQ rows and source metadata."""
    failure = {"success": False, "message": _UNAVAILABLE_MESSAGE, "results": [], "sources": []}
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
            return dict(failure, message="관련 FAQ를 찾지 못했습니다.")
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
