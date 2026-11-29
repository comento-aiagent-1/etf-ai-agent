# FAQ Agent 최종 검수 보고서

검증 기준: 2026-11-29 로컬 환경. DB·임베딩 재생성은 하지 않았으며 조회만 수행했습니다.

## 1. 정상 작동 범위

- 등록 질문의 정규화 완전 일치: CSV 저장 답변과 출처를 직접 반환합니다. 이 경로의 생성형 응답 호출은 0회입니다.
- 다른 표현의 FAQ 질문: 원문을 벡터 검색해 FAQ 근거를 사용합니다. 복수 근거가 반환되면 초급 등 선택 수준에 따라 답변을 정리합니다.
- FAQ 목록·카테고리·검색, 후속 질문 버튼·연속 클릭·만족도 평가 및 새 대화 처리는 자동 UI 테스트에서 검증했습니다.
- 복합 FAQ+시세 질문은 FAQ와 `get_etf_price`를 함께 호출했습니다. 상품이 특정되지 않은 가격 질문에는 상품명을 확인하도록 응답했습니다.
- 데이터 상태는 FAQ 75개, 상품 20개, `document_chunks` 95행, 최신 임베딩 FAQ ID 75개입니다. 이번 작업에서 데이터 적재·임베딩 생성은 실행하지 않았습니다.

## 2. 수정한 오류와 원인

- [orchestrator.py](./orchestrator.py)의 `_is_fund_definition_question` / `fast_route_question`: `FAQ_TERMS`가 ETF 약어·일부 금융 용어 위주여서 ETF 단어가 없는 펀드 설명형 질문을 규칙 라우터가 FAQ로 보내지 않았습니다. 펀드/금융상품, 거래·주식·지수 특성, 질문형 표현의 조합을 인식하도록 보완했습니다. 다른 전문 경로가 함께 있으면 복합 의도 분석으로 넘깁니다.
- [agent_tools.py](./agent_tools.py)의 `_faq_search_query` / `search_faq`: 원문만 임베딩하면 대상 질문의 최고 FAQ 점수가 0.2868로 기본 임계값 0.30보다 낮았습니다. 주식처럼 거래되는 펀드를 묻는 일반 표현에 ETF·상장지수펀드의 설명 단서를 덧붙여 검색하도록 했습니다. 임계값은 0.30 그대로입니다.
- [faq_agent.py](./faq_agent.py)의 `find_local_faq`: FAQ 제목이 더 긴 복합 질문에 포함되기만 해도 단일 저장 답변을 반환할 수 있었습니다. 이제 전체 질문 정규화가 FAQ 질문과 일치할 때만 로컬 직접 응답합니다. 자연어·복합 질문은 벡터 검색/기존 라우팅으로 이어집니다.
- [consultation.py](./consultation.py)의 `clarify` 경로: 여러 회사 주식에 투자하는 금융상품처럼 여러 해석이 가능한 질문은 ETF로 단정하지 않고 확인 질문을 반환합니다.
- 수정 파일: [orchestrator.py](./orchestrator.py), [agent_tools.py](./agent_tools.py), [faq_agent.py](./faq_agent.py), [consultation.py](./consultation.py); 회귀 테스트: [tests/test_consultation.py](./tests/test_consultation.py), [tests/test_faq_agent.py](./tests/test_faq_agent.py).

## 3. 데이터와 검색 점수

- FAQ 75개(F001–F075), 상품 20개, 임베딩 보유 고유 FAQ ID 75개, 전체 임베딩 청크 95개.
- 모델 `text-embedding-3-small`, 차원 1536, 실제 기준 유사도 임계값 0.30.
- 대상 질문 원문 최고점은 F003 0.2868로 임계값 미달이었습니다. 확장 검색어에서는 F003 0.6113, F046 0.5532, F001 0.5506이었습니다. F001은 상위 3건에 포함되며 최종 답변에 ETF 정의 근거와 출처가 표시됐습니다. 점수를 얻기 위해 임계값을 낮추지 않았습니다.

## 4. 사용자 질문 10개 및 추가 표현 3개 검증

13개를 실제 상담 경로로 실행했습니다. 대상 질문과 유사한 거래소 표현은 검색 보강 후 실제 재실행했습니다. 모호한 금융상품 질문은 이후 추가한 규칙 기반 확인 응답을 자동 테스트로 검증했습니다(유료 API 불필요). 점수는 해당 FAQ 벡터 검색 결과 기준입니다.

| # | 질문 | 실제 결과 및 상위 검색 | 판정 |
|---|---|---|---|
| 1 | ETF란 무엇인가요? | 로컬 저장 답변 F001, 출처·확인일 표시 | 통과 |
| 2 | etf가 뭔가요 | ETF 정의 답변; F001 0.604, F046 0.587, F011 0.579 | 통과 |
| 3 | ETF 사면 매년 돈이 얼마나 나가나요? | 비용 설명은 생성됐지만 상위가 분배금·세금 FAQ F074 0.443, F018 0.434, F019 0.430 | 부분 통과: 답변 주제와 검색 근거 불일치 |
| 4 | ETF를 한 주만 살 수 있나요? | 1주 매수 답변; F049 0.562, F012 0.545, F052 0.491 | 통과 |
| 5 | ETF가 상장폐지되면 어떻게 되나요? | 상장폐지·정산 설명; F039 0.607, F066 0.588 | 통과 |
| 6 | ETF에 대해 알려주세요. | ETF 개요; F001 0.554, F051 0.544, F018 0.525 | 통과 |
| 7 | ETF란 무엇인가요? 그리고 KODEX 200의 최근 종가도 알려주세요. | FAQ와 시세 경로 모두 실행. 종가 73,395원, NAV 73,450.1원(2026-11-26 기준) 표시 | 통과 |
| 8 | ETF 가격이 궁금해요. | 종목이 특정되지 않아 상품명/코드 확인 요청, 가격을 임의 생성하지 않음 | 통과 |
| 9 | ETF의 총보수는 무엇인가요? | 총보수 설명; F016 0.543, F025 0.374, F048 0.368 | 통과 |
| 10 | 주식처럼 사고팔 수 있는 펀드가 뭐야? | 원문 최고점 F003 0.2868로 실패. 확장 검색 후 ETF 정의와 일반 펀드 차이를 출처와 함께 답변; F001 상위 3위 0.551 | 수정 후 통과 |
| 11 | 여러 회사의 주식을 한 번에 살 수 있는 금융상품이 뭐야? | 첫 실시간 답변은 ETF로 단정. 수정 후 ETF와 일반 펀드 중 무엇을 뜻하는지 묻도록 변경 | 통과(확인 응답은 자동 테스트 검증) |
| 12 | 주식처럼 거래소에서 거래할 수 있는 펀드가 궁금해. | 검색 보강 후 ETF와 일반 펀드 차이를 답변했으나 출처에 상장폐지 FAQ가 포함됨 | 부분 통과: 관련성 낮은 검색 근거 포함 |
| 13 | 특정 지수를 따라가는 펀드는 어떤 상품이야? | “보통 ETF”라고 설명; F051 0.452, F003 0.419, F002 0.403 | 통과(표현상 유보 포함) |

기존 사용자 질문은 수정 후 9개 통과, 1개 부분 통과입니다. 추가 표현은 2개 통과, 1개 부분 통과입니다. 비용 표현의 주제 재순위화와 불필요한 후보 제외는 남은 개선사항입니다.

## 5. 테스트 결과와 제한

- 전체 자동 회귀: `python -m unittest discover -s tests -v` — 71개 중 70개 통과, 1개 skip. Skip은 `FAQ_RUN_LIVE_TESTS=1`이 필요한 opt-in 테스트입니다.
- Streamlit AppTest UI 테스트는 자동 회귀에 포함되어 통과했습니다. 실제 브라우저 UI를 새로 구동해 버튼을 누르는 테스트는 하지 않았습니다.
- 실제 OpenAI 임베딩·라우팅·답변 및 PostgreSQL 조회를 수행했습니다. 가격 조회도 실제 경로로 확인했습니다. API 청구 비용은 이 환경에서 측정하지 않았습니다.
- 정확 일치 FAQ 직접 응답은 저장 답변을 반환하며 생성형 호출이 없습니다. 이 경로는 선택 수준에 따라 저장 문구가 바뀌지 않습니다. 벡터·복합 근거 답변은 생성형 답변 프롬프트에 설명 수준을 반영합니다.
- API/DB 오류 안내와 빈 결과 처리는 Mock 테스트로 검증했으며, 실제 장애를 일으키는 운영 오류 테스트는 하지 않았습니다.

## 6. CSV 갱신과 DB 불일치 원인

- CSV 변경만으로 PostgreSQL이나 임베딩은 자동 갱신되지 않습니다. `build_database.py`와 `build_embeddings.py`를 별도로 실행해야 합니다.
- 근거: [build_database.py](./build_database.py)는 CSV를 읽어 upsert하지만 앱 시작 명령([infra/Dockerfile](./infra/Dockerfile))과 Compose 시작 과정은 Streamlit 실행만 합니다. 배포 workflow([.github/workflows/deploy.yml](./.github/workflows/deploy.yml))도 이미지 빌드·테스트·배포를 수행하며 DB 데이터 적재를 호출하지 않습니다.
- 따라서 CSV 75개와 DB 25개 상태는 DB에 마지막으로 적재된 시점이 CSV 확장 전이었을 가능성이 높습니다. 그 당시 실제 실행 기록은 코드만으로 확정할 수 없습니다.
- 향후 절차: 대상 DB 확인·백업 → `python build_database.py` → 처리/변경/총 건수 확인 → 유료 API 비용을 확인·승인한 뒤 `python build_embeddings.py` → 누락·오래된 임베딩 검증. 사용 절차는 [README.md](./README.md)에 설명되어 있습니다.
- 이번 검수 중 DB/임베딩 재생성, 운영 환경 변경, Docker 볼륨 조작은 하지 않았습니다.

## 7. Git 및 제출 전 조치

- 브랜치 `fix/faq-semantic-direct`, HEAD `c917e65`. 커밋·푸시·병합은 하지 않았습니다.
- 이번 수정 파일은 [agent_tools.py](./agent_tools.py), [orchestrator.py](./orchestrator.py), [faq_agent.py](./faq_agent.py), [consultation.py](./consultation.py), [tests/test_faq_agent.py](./tests/test_faq_agent.py), [tests/test_consultation.py](./tests/test_consultation.py)입니다. 시작 전부터 [app.py](./app.py), [consultation.py](./consultation.py), [faq_agent.py](./faq_agent.py), 두 테스트 파일에 미커밋 변경이 있었으므로, 겹치는 파일은 변경 전체를 최종 diff로 검토하세요.
- 현재 작업 트리에는 위 코드 변경 외에도 [FAQ_FINAL_VALIDATION.md](./FAQ_FINAL_VALIDATION.md), [PPT_PROJECT_EVIDENCE.txt](./PPT_PROJECT_EVIDENCE.txt), [presentation_materials/](./presentation_materials/)가 있습니다. 기존 내용을 보존했으며 최종 커밋 전 각 변경의 소유자·제출 여부를 확인하세요.
- [tests/test_agent.py](./tests/test_agent.py), [tests/test_classifier.py](./tests/test_classifier.py), [tests/test_etf_search.py](./tests/test_etf_search.py)는 0바이트입니다. 삭제하지 않았습니다. 사용/복구 필요 여부를 담당자와 확인하세요. 별도 미사용 프로덕션 코드는 이번 검수에서 확정하지 않았습니다.
- [make_submission.py](./make_submission.py)는 구형 파일 목록(SQLite DB·소문자 `faq.csv` 등)을 사용하고 실행 시 기존 제출 폴더와 ZIP을 삭제 후 다시 만듭니다. 이번에는 실행하지 않았습니다. 현재 PostgreSQL/FAQ Agent 구조 제출에 재사용하지 마세요.
- `.env`, API 키, `.streamlit/secrets.toml`, DB 백업·덤프, 로그, 캐시, `.venv`는 GitHub에 올리지 마세요. 오래된 `submission/` 자료와 SQLite 파일은 현재 코드와 맞는지 검토가 필요합니다. 이미 Git 추적 중인 파일은 `.gitignore`만으로 제외되지 않으므로 푸시 전 추적 여부를 확인하세요.
- 이전 `FAQ_FINAL_VALIDATION.md`는 과거 25 FAQ 상태 기록이므로 이번 보고서와 혼동하지 마세요.

## 8. 발표용 문장

“FAQ 검색에서 질문의 의도 라우팅과 임베딩 검색어를 함께 보완해 ETF라는 단어가 없는 자연어 질문도 검증된 FAQ 근거로 연결했습니다. 원문 유사도가 임계값에 미달한 원인을 실제 점수로 확인했고, 임계값을 낮추지 않은 채 개념 단서를 보강해 FAQ 정의와 출처를 제공했습니다. 복합 질문이 단일 FAQ 답변으로 조기 종료되지 않도록 직접 응답 조건도 정밀화했습니다.”
