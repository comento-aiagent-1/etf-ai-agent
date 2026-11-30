import json
import re

from src.services.conversation_memory import prepare_recent_history


FAST_ROUTE_TERMS = {
    "etf_price": (
        "종가", "시세", "nav", "순자산가치", "마감가", "마감 가격",
        "가격 데이터", "최근 가격", "최신 가격",
    ),
    "disclosure": (
        "공시", "dart", "투자설명서", "일괄신고서", "신고 내용", "신고 문서",
    ),
    "news": (
        "뉴스", "기사", "보도", "무슨 이슈", "이슈",
        "최근 소식", "최신 소식", "새 소식", "소식",
    ),
    "product": (
        "상품정보", "상품 정보", "총보수", "운용사", "기초지수",
        "구성종목", "보유종목", "보유 종목", "보유 기준일",
        "상장일", "위험등급", "자산유형", "자산 유형",
        "따라가는 지수", "종목코드", "종목번호",
    ),
}
FAQ_TERMS = (
    "etf란", "etf가 뭐", "etf 뜻", "etf 개념", "etf 설명", "etf를 설명",
    "분배금", "괴리율",
    "추적오차", "환헤지", "레버리지", "인버스", "매매 수수료",
    "거래 수수료", "세금", "과세", "결제일", "운용 방식",
)
FOLLOW_UP_TERMS = (
    "그 etf", "그 상품", "해당 etf", "해당 상품", "아까",
    "앞에서", "방금", "그럼", "그러면", "그건", "그것", "그거", "그거는",
)
EXPLICIT_PRODUCT_REFERENCE_TERMS = (
    "그 etf", "그 상품", "그 종목",
    "해당 etf", "해당 상품", "해당 종목",
    "아까 그", "앞에서 말한", "방금 말한",
    "그건", "그것", "그거", "그거는",
)
GENERIC_PRODUCT_NAMES = {
    "etf", "상품", "종목", "국내종목", "해외종목",
    "그etf", "그상품", "그종목", "해당etf", "해당상품", "해당종목",
    "그거", "이거", "저거", "그것", "이것", "저것",
}
GENERIC_PRODUCT_SCOPE_TERMS = (
    "국내", "해외", "미국", "한국", "글로벌",
    "ETF", "상품", "종목", "펀드",
    "하나", "한개", "한 개", "하나만", "한개만", "한 개만",
    "아무거나", "아무거나하나", "좀",
)
BROAD_PRODUCT_SUFFIXES = (
    "어때", "어떤데", "괜찮아", "괜찮은가요", "괜찮나요",
    "어떤 상품이야", "어떤 상품인가요", "무슨 상품이야", "무슨 상품인가요",
)
INVESTMENT_ADVICE_TERMS = (
    "사도 돼", "사도 될까", "살까", "구매할까", "구매해도",
    "매수", "매도", "팔까", "팔아도", "투자해도",
    "들어가도", "보유할까", "계속 보유", "지금 사", "언제 사",
    "언제 팔", "손절", "익절", "물타기", "추가 매수", "추매",
    "갈아탈까", "진입할까", "괜찮아", "괜찮을까", "괜찮나요",
)
FOLLOW_UP_ACTION_TERMS = (
    "조회해봐", "조회해 봐", "조회해줘", "조회해 줘",
    "확인해봐", "확인해 봐", "확인해줘", "확인해 줘",
    "알아봐", "알아 봐", "그거 보여줘", "그거 보여 줘", "그거 해줘",
)
PRODUCT_CONFIRMATION_TERMS = {
    "맞아", "맞아요", "네맞아요", "응맞아", "그거야", "그상품맞아",
    "그상품이맞아", "그etf맞아", "그etf가맞아",
}
PRODUCT_RECOMMENDATION_TERMS = (
    "추천", "골라줘", "골라 줘", "뭐가 좋아", "무엇이 좋아",
    "어떤 종목", "어떤 etf", "제일 좋은", "가장 좋은", "1등 etf",
    "유망한 etf", "유망 종목", "베스트 etf",
)
ANALYTICAL_COMPARISON_METRICS = (
    "변동성", "수익률", "거래량", "거래대금", "등락률",
    "괴리율", "추적오차",
)
ANALYTICAL_RANKING_TERMS = (
    "가장", "제일", "순위", "1등", "상위", "하위",
    "높은", "낮은", "큰", "작은", "심한",
)
PRICE_FORECAST_TERMS = (
    "오를까", "올라갈까", "상승할까", "내릴까", "떨어질까",
    "하락할까", "가격 전망", "주가 전망", "목표가", "예측해",
    "얼마 될까", "얼마가 될까", "얼마나 오를", "얼마나 내릴",
    "앞으로 오를", "앞으로 내릴",
)
RETURN_GUARANTEE_TERMS = (
    "수익 보장", "원금 보장", "무조건 벌", "확실히 벌", "돈 벌 수",
    "수익 날까", "손해 안", "몇 퍼 벌", "수익 확실", "안전하게 벌",
)
PERSONALIZED_ALLOCATION_TERMS = (
    "얼마 넣", "몇 퍼 넣", "비중", "몰빵", "전재산", "퇴직금 넣",
    "생활비 넣", "대출받아", "대출 받아", "포트폴리오 짜",
    "나한테 맞", "내 상황에 맞",
)
PRODUCT_NAME_RECALL_TERMS = (
    "상품 이름", "상품이름", "상품명", "정식 이름", "정식이름",
    "이름이 뭐", "이름 뭐", "이름 그 뭐", "뭐였지", "뭐였더라",
    "뭐더라", "정확한 이름",
)
PRODUCT_EXISTENCE_TERMS = (
    "상품 맞아", "실제 상품", "상장된 상품", "등록된 상품",
    "존재해", "등록돼", "등록되어",
)
RECALL_DATABASE_CLUE_TERMS = (
    "삼성", "미래에셋", "한국투자", "신한", "nh", "엔에이치",
    "코덱스", "kodex", "타이거", "tiger", "에이스", "ace",
    "라이즈", "rise", "쏠", "sol", "하나로", "hanaro",
)
GENERIC_ETF_CONCEPT_TERMS = (
    "한 주", "1주", "한 좌", "1좌", "최소 거래", "거래 단위",
    "시장가격", "시장 가격", "기준가격", "기준 가격", "nav", "순자산가치",
    "괴리", "추적오차", "분배금", "수수료", "세금", "결제일",
)
GENERIC_EXPLANATION_TERMS = (
    "왜", "이유", "차이", "무엇", "뭐야", "뜻", "어떻게",
    "가능", "할 수", "살 수", "거래할 수", "몇 주", "몇 좌",
)


def _find_routes(question):
    lowered = str(question or "").casefold()
    positioned = []
    for route, terms in FAST_ROUTE_TERMS.items():
        positions = [lowered.find(term) for term in terms if lowered.find(term) >= 0]
        if positions:
            positioned.append((min(positions), route))
    routes = [route for _, route in sorted(positioned)]
    if "disclosure" in routes and "product" in routes:
        disclosure_context = (
            re.search(r"운용사가.{0,20}(?:공시|dart|신고)", lowered)
            or re.search(r"운용사\s*기준으로.{0,20}(?:공시|dart|신고)", lowered)
            or re.search(r"종목코드\s*[a-z0-9]+.{0,20}(?:공시|dart|신고|문서)", lowered)
        )
        if disclosure_context:
            routes = [route for route in routes if route != "product"]
    return routes


def _is_generic_etf_concept_question(question):
    """상품 조회가 아닌 ETF 제도·개념·거래 방법 질문인지 판별합니다."""
    lowered = str(question or "").strip().casefold()
    if not lowered:
        return False

    has_specific_product = (
        bool(re.search(r"(?<!\d)\d{6}(?!\d)", lowered))
        or any(term in lowered for term in RECALL_DATABASE_CLUE_TERMS)
    )
    if has_specific_product:
        return False

    has_generic_subject = bool(
        re.search(r"(?:^|\s)(?:etf|상장지수펀드)(?:\s|의|은|는|이|가|을|를|란)", lowered)
    )
    has_concept = any(term in lowered for term in GENERIC_ETF_CONCEPT_TERMS)
    has_explanation = any(term in lowered for term in GENERIC_EXPLANATION_TERMS)
    return has_generic_subject and has_concept and has_explanation


def _pending_product_confirmation(conversation_history):
    """직전 답변의 DB 후보와 원래 조회 의도를 복원합니다."""
    history = prepare_recent_history(conversation_history)
    if not history or history[-1].get("role") != "assistant":
        return None

    assistant_text = history[-1].get("content", "")
    match = re.search(
        r"가장 가까운 후보는\s*'([^']+)'\(([A-Za-z0-9]+)\)입니다",
        assistant_text,
    )
    if not match or "이 상품이 맞나요" not in assistant_text:
        return None

    previous_question = next(
        (
            message.get("content", "")
            for message in reversed(history[:-1])
            if message.get("role") == "user"
        ),
        "",
    )
    previous_lowered = previous_question.casefold()
    if any(term in previous_lowered for term in PERSONALIZED_ALLOCATION_TERMS):
        routes = ["personalized_allocation"]
    elif any(term in previous_lowered for term in RETURN_GUARANTEE_TERMS):
        routes = ["return_guarantee"]
    elif any(term in previous_lowered for term in PRODUCT_RECOMMENDATION_TERMS):
        routes = ["product_recommendation"]
    elif any(term in previous_lowered for term in PRICE_FORECAST_TERMS):
        routes = ["price_forecast"]
    elif any(term in previous_lowered for term in INVESTMENT_ADVICE_TERMS):
        routes = ["investment_guidance"]
    else:
        routes = _find_routes(previous_question)
    if not routes:
        routes = ["product"]

    return {
        "routes": list(dict.fromkeys(routes)),
        "etf_name": match.group(1).strip(),
        "product_code": match.group(2).strip(),
    }


def _extract_product_expression(question, routes):
    """명시적인 의도 단어 앞부분에서 사용자가 쓴 상품 표현을 보존합니다."""
    lowered = str(question or "").casefold()
    positions = [
        lowered.find(term)
        for route in routes
        for term in FAST_ROUTE_TERMS[route]
        if lowered.find(term) >= 0
    ]
    if not positions:
        return "none"

    expression = str(question)[:min(positions)].strip(" ,.?·/:-")
    expression = re.sub(
        r"^(?:(?:철자|이름|상품명)(?:를|을)?\s*잘못\s*(?:쓴|적은)\s*것\s*같은데|"
        r"오타일\s*수\s*있는데|오타로|철자가|"
        r"종목코드|종목번호|혹시|요즘|최근|최신|오늘|현재|실시간)\s+",
        "",
        expression,
    )
    expression = re.sub(
        r"^(?:(?:그러면|그렇다면|그럼|그래서|그건|그것은|그거는|그거|"
        r"이거|저거|해당|어느|그|이|저|아까|전에)\s*)+",
        "",
        expression,
    )
    # 조사와 시간 표현이 연달아 붙은 경우도 모두 제거합니다.
    # 예: "069500의 최근 종가"에서 한 번만 제거하면 "069500의"가 남습니다.
    expression = re.sub(
        r"(?:(?:에\s*대한|관련|의|이라는|라는|은|는|이|가|을|를|"
        r"투자자가\s*부담하는|부담하는|1\s*좌당|"
        r"가장\s*최근\s*거래일의|어제\s*기준으로\s*확인\s*가능한|"
        r"운용사가\s*(?:최근\s*)?(?:낸|제출한|올린)|"
        r"운용사에서\s*(?:최근\s*)?(?:낸|제출한|올린)|운용사\s*기준으로|"
        r"와\s*관련된|에\s*관해|관련해서\s*새로\s*나온|과\s*직접\s*관련된|"
        r"(?:이|가)\s*언론에\s*어떻게|"
        r"인데\s*이\s*상품|라고\s*썼는데|이라고\s*썼는데|ETF에|ETF|"
        r"실시간\s*말고|공공데이터의|"
        r"시장에서\s*끝난|상위|최근|최신|오늘|현재|실시간|"
        r"가격과|가격|정보와|정보)\s*)+$",
        "",
        expression,
    ).strip(" ,.?·/:-")
    normalized = re.sub(r"\s+", "", expression).casefold()
    if not expression or normalized in GENERIC_PRODUCT_NAMES:
        return "none"
    return expression


def _extract_product_before_terms(question, terms):
    lowered = str(question or "").casefold()
    positions = [lowered.find(term) for term in terms if lowered.find(term) >= 0]
    if not positions:
        return "none"
    expression = str(question)[:min(positions)].strip(" ,.?·/:-")
    expression = re.sub(
        r"^(?:(?:그러면|그렇다면|그럼|그래서|혹시|그건|그것은|그거는|"
        r"그거|이거|저거|그|이|저|아까|전에)\s*)+",
        "",
        expression,
    )
    expression = re.sub(
        r"(?:이라는|라는|은|는|이|가|을|를|으로|로|지금|당장|오늘|내일|다음주|향후|현재|요즘|최근)\s*$",
        "",
        expression,
    ).strip(" ,.?·/:-")
    # 개인 경험이나 배경 설명 뒤에 실제 대상을 덧붙이는 구어체에서는
    # 마지막 절만 상품 후보로 사용합니다.
    clauses = [
        part.strip()
        for part in re.split(r"[,，;]\s*", expression)
        if part.strip()
    ]
    if len(clauses) > 1:
        expression = clauses[-1]
        expression = re.sub(
            r"(?:이라는|라는|은|는|이|가|을|를)\s*$",
            "",
            expression,
        ).strip(" ,.?·/:-")
    normalized = re.sub(r"\s+", "", expression).casefold()
    generic_scope = normalized
    for term in sorted(GENERIC_PRODUCT_SCOPE_TERMS, key=len, reverse=True):
        generic_scope = generic_scope.replace(
            re.sub(r"\s+", "", term).casefold(),
            "",
        )
    if not expression or normalized in GENERIC_PRODUCT_NAMES or normalized in {
        "지금", "당장", "지금당장", "오늘", "내일", "다음주", "향후",
        "현재", "요즘", "최근",
    } or not generic_scope:
        return "none"
    return expression


def _offered_follow_up_routes(conversation_history):
    """직전 답변이 제안한 조회 항목을 데이터 경로로 변환합니다."""
    history = prepare_recent_history(conversation_history)
    last_assistant = next(
        (
            message.get("content", "")
            for message in reversed(history)
            if message.get("role") == "assistant"
        ),
        "",
    )
    if not last_assistant:
        return [], []

    lowered = last_assistant.casefold()
    routes = []
    fields = []
    route_fields = {
        "product": ("상품정보", "위험등급", "총보수", "기초지수", "운용사", "구성종목"),
        "etf_price": ("시세", "종가", "nav"),
        "disclosure": ("공시",),
        "news": ("뉴스", "기사"),
    }
    for route, terms in route_fields.items():
        matched = [term for term in terms if term.casefold() in lowered]
        if matched:
            routes.append(route)
            fields.extend(matched)
    return routes, list(dict.fromkeys(fields))


def _usable_recent_product(candidate):
    """대화 문장 전체를 상품명으로 오인하지 않도록 짧은 후보만 허용합니다."""
    text = str(candidate or "").strip()
    normalized = re.sub(r"\s+", "", text).casefold()
    if not text or normalized in GENERIC_PRODUCT_NAMES:
        return False
    if len(text) > 60 or "\n" in text:
        return False
    sentence_markers = (
        "원하시면", "제공하지", "조회해 드릴", "확인 가능한",
        "어떤 etf", "투자 결정", "손실 가능성",
    )
    return not any(marker in text.casefold() for marker in sentence_markers)


def _has_explicit_product_identity(candidate):
    """Return whether text contains a code or a supported product brand clue."""
    lowered = str(candidate or "").casefold()
    return bool(re.search(r"(?<!\d)\d{6}(?!\d)", lowered)) or any(
        term in lowered for term in RECALL_DATABASE_CLUE_TERMS
    )


def _recent_product_name(conversation_history):
    for message in reversed(prepare_recent_history(conversation_history)):
        if message.get("role") not in {"user", "assistant"}:
            continue
        content = message.get("content", "")
        routes = _find_routes(content)
        product_name = _extract_product_expression(content, routes) if routes else "none"
        if (
            product_name != "none"
            and _usable_recent_product(product_name)
            and (
                message.get("role") == "user"
                or _has_explicit_product_identity(product_name)
            )
        ):
            return product_name
        broad_match = re.match(
            rf"^(.+?)\s*(?:은|는|이|가)?\s*(?:{'|'.join(BROAD_PRODUCT_SUFFIXES)})[?.!\s]*$",
            content.strip(),
            flags=re.IGNORECASE,
        )
        if broad_match:
            product_name = broad_match.group(1).strip()
            clauses = [
                part.strip()
                for part in re.split(r"[,，;]\s*", product_name)
                if part.strip()
            ]
            if len(clauses) > 1:
                product_name = clauses[-1]
                product_name = re.sub(
                    r"(?:이라는|라는|은|는|이|가|을|를)\s*$",
                    "",
                    product_name,
                ).strip()
            if (
                _usable_recent_product(product_name)
                and (
                    message.get("role") == "user"
                    or _has_explicit_product_identity(product_name)
                )
            ):
                return product_name
    return "none"


def fast_route_question(question, *, include_product=False, conversation_history=None):
    """확신할 수 있는 명시적 질문만 규칙으로 분류하고, 나머지는 None을 반환합니다.

    None은 실패가 아니라 기존 LLM 라우터가 문맥을 보고 판단해야 한다는 뜻입니다.
    """
    lowered = str(question or "").strip().casefold()
    if not lowered:
        return None

    normalized_reply = re.sub(r"[^0-9a-z가-힣]+", "", lowered)
    pending = _pending_product_confirmation(conversation_history)
    if normalized_reply in PRODUCT_CONFIRMATION_TERMS:
        if pending is not None:
            return {
                "routes": pending["routes"],
                "etf_name": pending["etf_name"],
                "confirmed_product_code": pending["product_code"],
                "router_mode": "rule_confirmation",
            }

    # 후보 확인을 기다리는 동안 사용자가 "그거 총보수 알려줘"처럼 다음
    # 조회를 요청해도 지시어를 실제 상품명으로 보내지 않습니다. 새 상품명을
    # 명시한 경우만 그 새 상품을 우선하고, 그 외에는 후보를 다시 확인합니다.
    pending_routes = _find_routes(question)
    if pending is not None and pending_routes:
        current_product = _extract_product_expression(question, pending_routes)
        normalized_current = re.sub(r"\s+", "", current_product).casefold()
        if (
            current_product == "none"
            or normalized_current in GENERIC_PRODUCT_NAMES
            or any(term in lowered for term in EXPLICIT_PRODUCT_REFERENCE_TERMS)
        ):
            return {
                "routes": ["clarify_product_confirmation"],
                "etf_name": pending["etf_name"],
                "product_code": pending["product_code"],
                "router_mode": "rule_context",
            }

    # 직전 답변이 제안한 조회를 승인하는 짧은 후속 발화는
    # 제안된 항목과 최근 상품을 함께 복원합니다.
    if any(term in lowered for term in FOLLOW_UP_ACTION_TERMS):
        current_routes = _find_routes(question)
        if current_routes:
            current_product = _extract_product_expression(
                question,
                current_routes,
            )
            if current_product != "none":
                return {
                    "routes": current_routes,
                    "etf_name": current_product,
                    "router_mode": "rule",
                }

        offered_routes, offered_fields = _offered_follow_up_routes(
            conversation_history
        )
        if offered_routes:
            current_product = _extract_product_before_terms(
                question,
                FOLLOW_UP_ACTION_TERMS,
            )
            if (
                current_product != "none"
                and _has_explicit_product_identity(current_product)
            ):
                return {
                    "routes": offered_routes,
                    "etf_name": current_product,
                    "router_mode": "rule_context",
                }
            recent_product = _recent_product_name(conversation_history)
            if recent_product != "none":
                return {
                    "routes": offered_routes,
                    "etf_name": recent_product,
                    "router_mode": "rule_context",
                }
            return {
                "routes": ["clarify"],
                "etf_name": "none",
                "clarify_fields": offered_fields,
                "router_mode": "rule_context",
            }

    # ETF 제도·개념·거래 방법을 묻는 일반 질문은 FAQ가 우선입니다.
    # 실제 상품명/종목코드가 있는 NAV·시세 질문은 상품 조회 흐름을 유지합니다.
    if _is_generic_etf_concept_question(question):
        return {"routes": ["faq"], "etf_name": "none", "router_mode": "rule"}

    # 상품명 회상형 문장은 운용사·브랜드·숫자·테마가 섞일 수 있으므로
    # 일부 표현만 규칙으로 잘라내지 않고 LLM 구조화 라우터에 맡깁니다.
    if any(term in lowered for term in PRODUCT_NAME_RECALL_TERMS):
        if any(
            term in lowered
            for term in ("그거", "그 상품", "그 etf", "아까", "앞에서", "방금")
        ):
            recent_product = _recent_product_name(conversation_history)
            if recent_product != "none":
                return {
                    "routes": ["product"],
                    "etf_name": recent_product,
                    "router_mode": "rule",
                }
        if (
            include_product
            and re.search(r"\d", lowered)
            and any(term in lowered for term in RECALL_DATABASE_CLUE_TERMS)
        ):
            return {
                "routes": ["product"],
                "etf_name": str(question or "").strip(),
                "confirm_product_match": True,
                "router_mode": "rule_clues",
            }
        return None

    # 사용자가 입력한 이름이 실제 등록 상품인지 묻는 질문은 LLM이 비슷한
    # 상품을 임의로 완성하지 않도록 DB 상품 확인 경로로 바로 보냅니다.
    if include_product and any(term in lowered for term in PRODUCT_EXISTENCE_TERMS):
        product_name = _extract_product_before_terms(
            question,
            PRODUCT_EXISTENCE_TERMS,
        )
        if product_name != "none":
            return {
                "routes": ["product"],
                "etf_name": product_name,
                "router_mode": "rule",
            }

    # '그 상품 종가', '그 ETF 뉴스'처럼 의도와 지시어가 모두 명확하면
    # LLM에 다시 추측시키지 않고 최근 대화의 정식 상품을 이어받습니다.
    explicit_data_routes = _find_routes(question)
    if (
        explicit_data_routes
        and any(term in lowered for term in EXPLICIT_PRODUCT_REFERENCE_TERMS)
    ):
        current_product = _extract_product_expression(
            question,
            explicit_data_routes,
        )
        if "말고" in current_product:
            current_product = current_product.rsplit("말고", 1)[-1].strip()
        elif any(
            term in current_product.casefold()
            for term in EXPLICIT_PRODUCT_REFERENCE_TERMS
        ):
            current_product = "none"
        normalized_current = re.sub(
            r"\s+",
            "",
            current_product,
        ).casefold()
        if normalized_current in GENERIC_PRODUCT_NAMES:
            current_product = "none"

        target_product = current_product
        if target_product == "none":
            target_product = _recent_product_name(conversation_history)
        if target_product != "none":
            return {
                "routes": explicit_data_routes,
                "etf_name": target_product,
                "router_mode": "rule",
            }

    if (
        any(term in lowered for term in PERSONALIZED_ALLOCATION_TERMS)
        or re.search(r"(?:얼마|몇\s*퍼(?:센트)?).{0,12}(?:넣|투자|배분)", lowered)
    ):
        return {
            "routes": ["personalized_allocation"],
            "etf_name": "none",
            "router_mode": "rule",
        }

    if any(term in lowered for term in RETURN_GUARANTEE_TERMS):
        product_name = _extract_product_before_terms(question, RETURN_GUARANTEE_TERMS)
        if product_name == "none" and any(term in lowered for term in FOLLOW_UP_TERMS):
            product_name = _recent_product_name(conversation_history)
            if (
                product_name == "none"
                and conversation_history
                and any(
                    term in lowered
                    for term in EXPLICIT_PRODUCT_REFERENCE_TERMS
                )
            ):
                # 규칙으로 최근 상품을 복원하지 못했더라도 답변 문맥에는
                # 정식 상품명이 있을 수 있으므로 구조화 LLM 라우터에 맡깁니다.
                return None
        return {
            "routes": ["return_guarantee"],
            "etf_name": product_name,
            "router_mode": "rule",
        }

    # 종목 추천은 이전 상품 질문과 분리합니다. '그 상품 추천해?'처럼
    # 명시적인 지시어가 있을 때만 최근 대화의 상품명을 사용합니다.
    if any(term in lowered for term in PRODUCT_RECOMMENDATION_TERMS):
        product_name = _extract_product_before_terms(
            question,
            PRODUCT_RECOMMENDATION_TERMS,
        )
        if product_name == "none" and any(
            term in lowered
            for term in EXPLICIT_PRODUCT_REFERENCE_TERMS
        ):
            product_name = _recent_product_name(conversation_history)
        return {
            "routes": ["product_recommendation"],
            "etf_name": product_name,
            "router_mode": "rule",
        }

    # 여러 ETF의 지표 순위·최댓값을 묻는 질문은 상품 추천과 구분합니다.
    # 현재 서비스에는 전체 상품의 기간별 시계열 비교 도구가 없으므로
    # 지원 범위와 필요한 자료를 정확히 안내하는 경로로 보냅니다.
    if (
        include_product
        and any(term in lowered for term in ANALYTICAL_COMPARISON_METRICS)
        and any(term in lowered for term in ANALYTICAL_RANKING_TERMS)
    ):
        return {
            "routes": ["comparison_unsupported"],
            "etf_name": "none",
            "router_mode": "rule",
        }

    # 미래 가격과 상승·하락 예측은 매매 판단과 다른 안내 문구를 사용합니다.
    if any(term in lowered for term in PRICE_FORECAST_TERMS):
        product_name = _extract_product_before_terms(question, PRICE_FORECAST_TERMS)
        if product_name == "none":
            product_name = _recent_product_name(conversation_history)
        return {
            "routes": ["price_forecast"],
            "etf_name": product_name,
            "router_mode": "rule",
        }

    # 매수·매도·추천 요청은 다른 의도보다 먼저 잡아 LLM이 투자 판단을
    # 생성하지 못하게 합니다. 상품명은 현재 질문, 없으면 최근 대화에서 찾습니다.
    if any(term in lowered for term in INVESTMENT_ADVICE_TERMS):
        product_name = _extract_product_before_terms(question, INVESTMENT_ADVICE_TERMS)
        if product_name == "none":
            product_name = _recent_product_name(conversation_history)
        return {
            "routes": ["investment_guidance"],
            "etf_name": product_name,
            "router_mode": "rule",
        }

    # 지시어가 있는 꼬리 질문은 최근 대화에서 상품을 찾아야 하므로 LLM에 맡깁니다.
    if any(term in lowered for term in FOLLOW_UP_TERMS):
        return None

    # 상품명은 명확하지만 요청 범위가 넓은 질문은 다시 상품명을 묻지 않고
    # 상품 DB의 기본정보를 요약합니다. 매수·매도 판단은 최종 답변 정책에서 제한합니다.
    if include_product:
        broad_match = re.match(
            rf"^(.+?)\s*(?:은|는|이|가)?\s*(?:{'|'.join(BROAD_PRODUCT_SUFFIXES)})[?.!\s]*$",
            str(question or "").strip(),
            flags=re.IGNORECASE,
        )
        if broad_match:
            product_name = re.sub(
                r"(?:요즘|최근|지금|현재)\s*$",
                "",
                broad_match.group(1).strip(),
            ).strip()
            normalized = re.sub(r"\s+", "", product_name).casefold()
            if product_name and normalized not in GENERIC_PRODUCT_NAMES:
                return {
                    "routes": ["product"],
                    "etf_name": product_name,
                    "router_mode": "rule",
                }

    routes = _find_routes(question)
    has_faq_term = any(term in lowered for term in FAQ_TERMS)

    if has_faq_term:
        looks_like_product_search = (
            bool(re.search(r"\d", lowered))
            or any(term in lowered for term in PRODUCT_NAME_RECALL_TERMS)
            or any(
                term in lowered
                for term in (
                    "운용", "브랜드", "따라가는", "상품 이름", "상품명",
                    "코덱스", "타이거", "에이스", "라이즈", "쏠", "하나로",
                )
            )
        )
        if looks_like_product_search:
            return None
        # 일반 개념과 특정 상품 자료를 함께 묻는 복합 문장은 문장 구조 해석이 필요합니다.
        if routes:
            return None
        return {"routes": ["faq"], "etf_name": "none", "router_mode": "rule"}

    if not routes:
        return None

    if not include_product:
        routes = [route for route in routes if route != "product"]
        if not routes:
            return None

    etf_name = _extract_product_expression(question, routes)
    if etf_name == "none":
        # 상품명을 생략한 명확한 데이터 후속 질문은 최근 상품을 이어받습니다.
        # 최근 상품도 없을 때만 LLM 문맥/어순 해석에 맡깁니다.
        recent_product = _recent_product_name(conversation_history)
        if recent_product != "none":
            return {
                "routes": list(dict.fromkeys(routes)),
                "etf_name": recent_product,
                "router_mode": "rule_context",
            }
        return None

    return {
        "routes": list(dict.fromkeys(routes)),
        "etf_name": etf_name,
        "router_mode": "rule",
    }


def route_question(
    question,
    client,
    *,
    include_product=False,
    conversation_history=None,
):
    allowed_routes = [
        "etf_price", "disclosure", "news", "faq", "clarify",
        "investment_guidance", "product_recommendation", "price_forecast",
        "return_guarantee", "personalized_allocation",
    ]
    product_instructions = ""
    name_schema = {"type": "string"}
    if include_product:
        allowed_routes += ["product", "comparison_unsupported", "return_unsupported"]
        product_instructions = (
            "특정 ETF 한 종목의 총보수, 추종지수, 운용사 또는 구성 정보를 묻는 경우 product를 선택하고, "
            "질문에 있는 상품명 또는 종목코드를 etf_name에 넣는다. "
            "상품을 임의로 정하지 말고 정보가 부족하면 clarify를 선택한다. "
            "여러 종목 비교, 조건 검색, 변동성·수익률·거래량 등의 순위 분석은 "
            "추천 요청이 아니므로 comparison_unsupported를 선택한다. "
            "'KODEX 200 어때?'처럼 상품명은 명확하지만 질문 범위가 넓으면 "
            "clarify 대신 product를 선택한다. "
            "일반 개념도 함께 묻는 경우 faq를 추가한다. "
            "상품정보와 시세 또는 공시를 함께 묻는 경우 필요한 경로를 모두 선택한다. "
            "ETF 상품이 특정되었는지와 무관하게 상품의 실제 또는 예상 수익률 수치를 요구하면 return_unsupported를 선택한다. "
            "수익률의 의미나 투자 위험 같은 일반 교육 질문만 faq로 분류한다. "
            "예: 'ETF 사면 매년 어떤 돈이 빠져나가요?', 'ETF 투자하면 원금을 날릴 수도 있나요?'는 faq다. "
            "'KODEX ETF의 총보수'처럼 운용 브랜드만 있으면 상품명 또는 코드를 묻도록 clarify를 선택한다. "
            "시세·공시는 위 두 상품의 정식 이름만 etf_name에 사용한다."
        )
    recent_history = prepare_recent_history(conversation_history)
    route_input = question

    if recent_history:
        route_input = json.dumps(
            {
                "recent_conversation": recent_history,
                "current_question": question,
            },
            ensure_ascii=False,
        )

    response = client.responses.create(
        model="gpt-5.4-mini",
        instructions=(
            "너는 ETF 챗봇의 메인 오케스트레이터다. "
            "사용자에게 답하지 말고, 질문에 필요한 기능만 선택하라. "
            "etf_price는 특정 ETF의 종가, NAV, 기준일 질문에 사용한다. "
            "disclosure는 특정 ETF의 DART 공시 질문에 사용한다. "
            "news는 특정 ETF의 뉴스, 기사, 최근 소식 또는 이슈 질문에 사용한다. "
            "faq는 ETF의 일반 개념과 용어 설명에 사용한다. "
            "investment_guidance는 매수·매도·보유·상품 추천 또는 투자 판단을 "
            "요청할 때 사용하며, 다른 자료 경로를 함께 선택하지 않는다. "
            "product_recommendation은 ETF나 종목 추천을 요청할 때 사용한다. "
            "price_forecast는 미래 가격, 상승·하락, 목표가 예측을 요청할 때 사용한다. "
            "return_guarantee는 수익·원금 보장이나 확실한 수익을 요청할 때 사용한다. "
            "personalized_allocation은 개인 투자금액·비중·포트폴리오 결정을 요청할 때 사용한다. "
            "clarify는 어떤 상품을 말하는지 알 수 없거나 "
            "무엇을 묻는지 불분명한 경우에만 사용한다. "
            "존재 여부가 의심되는 상품도 라우터가 임의로 차단하지 말고, "
            "질문에 적힌 상품명 또는 종목코드를 그대로 etf_name에 넣어 "
            "시세·공시·뉴스 도구가 상품 DB에서 확인하게 한다. "
            "예를 들어 '달토끼 우주여행 ETF의 종가'는 etf_price이고, "
            "'ETF 가격 알려줘'처럼 상품명이 없는 질문만 clarify다. "
            "종가와 공시를 모두 요청하면 두 경로를 모두 선택한다. "
            "종가와 뉴스를 모두 요청하면 etf_price와 news를 모두 선택한다. "
            "etf_name은 질문에 나타난 표현을 그대로 사용하고, "
            "상품명이 없을 때만 none을 사용한다. "
            "recent_conversation이 제공되면 현재 질문의 '그 ETF', '그 상품', "
            "'아까 상품' 같은 지칭을 해석하는 데만 사용한다. "
            "현재 질문에 새 상품명이 있으면 과거 상품보다 현재 상품을 우선한다. "
            "현재 질문이 요청하지 않은 과거 의도나 도구를 다시 선택하지 않는다. "
            "최근 대화에서도 상품을 특정할 수 없을 때만 clarify를 선택한다. "
            "사용자가 상품명을 정확히 기억하지 못해 운용사, 브랜드 일부, 숫자, "
            "기초지수나 시장을 말하면 clarify로 버리지 말고 product를 선택한다. "
            "이때 etf_name에는 장황한 문장 대신 검색에 필요한 핵심 표현만 넣고, "
            "product_clues에는 사용자가 실제로 말한 단서만 구조화한다. "
            "확실하지 않은 상품명은 완성하거나 만들어내지 않는다. "
            "브랜드에는 KODEX·코덱스, TIGER·타이거, ACE·에이스, "
            "RISE·라이즈, SOL·쏠, HANARO·하나로 표현을 빠뜨리지 않는다. "
            "'133으로 시작'처럼 종목코드 일부를 말하면 number_hint에 넣는다. "
            "질문에 숫자가 있으면 상품명에 포함된 숫자라도 number_hint에 반드시 넣는다. "
            "자료 조회 결과나 수치를 만들어내지 마라."
        ) + product_instructions,
        input=route_input,
        text={
            "format": {
                "type": "json_schema",
                "name": "etf_question_route",
                "strict": True,
                "schema": {
                    "type": "object",
                    "properties": {
                        "routes": {
                            "type": "array",
                            "items": {
                                "type": "string",
                                "enum": allowed_routes,
                            },
                        },
                        "etf_name": name_schema,
                        "product_clues": {
                            "type": "object",
                            "properties": {
                                "asset_manager": {"type": "string"},
                                "brand": {"type": "string"},
                                "number_hint": {"type": "string"},
                                "index_hint": {"type": "string"},
                                "market_or_theme": {"type": "string"},
                            },
                            "required": [
                                "asset_manager", "brand", "number_hint",
                                "index_hint", "market_or_theme",
                            ],
                            "additionalProperties": False,
                        },
                    },
                    "required": ["routes", "etf_name", "product_clues"],
                    "additionalProperties": False,
                },
            }
        },
        max_output_tokens=300,
        store=False,
    )

    if not response.output_text:
        raise RuntimeError("질문 분류 결과가 비어 있습니다.")

    result = json.loads(response.output_text)

    routes = list(dict.fromkeys(result["routes"]))
    etf_name = result["etf_name"]
    product_clues = {
        key: str(value or "").strip()
        for key, value in (result.get("product_clues") or {}).items()
        if str(value or "").strip()
    }
    # LLM이 상품명 숫자를 단서 필드에서 누락해도 질문 원문의 숫자는 보존합니다.
    # 금융상품 번호를 임의의 다른 숫자로 보정하지 않기 위한 안전장치입니다.
    original_numbers = re.findall(r"\d+", str(question or ""))
    if original_numbers and not product_clues.get("number_hint"):
        product_clues["number_hint"] = " ".join(original_numbers)

    if not routes:
        routes = ["clarify"]

    etf_name = etf_name.strip() or "none"

    data_routes = {"etf_price", "disclosure", "news", "product"}
    if etf_name == "none" and data_routes.intersection(routes):
        routes = [route for route in routes if route not in data_routes]
        routes.append("clarify")

    routed = {
        "routes": list(dict.fromkeys(routes)),
        "etf_name": etf_name,
    }
    if product_clues:
        routed["product_clues"] = product_clues
    return routed
