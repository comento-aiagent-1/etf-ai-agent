import unittest
from unittest.mock import Mock, patch

from faq_agent import run_faq_agent
from orchestrator import route_question


class FaqAgentTest(unittest.TestCase):
    def test_exact_faq_question_uses_local_answer_without_vector_api(self):
        with patch("agent_tools.search_faq_vectors") as search:
            response = run_faq_agent("ETF란 무엇인가요?")

        search.assert_not_called()
        self.assertTrue(response["success"])
        self.assertEqual(response["results"][0]["faq_id"], "F001")
        self.assertTrue(response["results"][0]["answer"])
        self.assertTrue(response["sources"][0]["source_url"])

    def test_common_faq_paraphrases_use_verified_local_evidence(self):
        cases = {
            "장중에 보는 추정 순자산가치는 무엇이야?": "F008",
            "ETF가 NAV보다 비싸거나 싸게 거래되는 비율은 뭐야?": "F009",
            "호가를 계속 제시하는 LP가 하는 역할이 뭐야?": "F013",
            "ETF 주문 전에 종목코드나 거래량 같은 무엇을 확인해야 해?": "F015",
        }
        with patch("faq_agent.search_faq") as tool:
            for question, expected_id in cases.items():
                with self.subTest(question=question):
                    response = run_faq_agent(question)
                    self.assertTrue(response["success"])
                    self.assertEqual(response["results"][0]["faq_id"], expected_id)
                    self.assertTrue(response["sources"][0]["source_url"])
            tool.invoke.assert_not_called()

    def test_domain_concept_combinations_handle_natural_inflections(self):
        cases = {
            "시장가격이랑 순자산가치가 왜 서로 다르게 나와요?": "F007",
            "거래 중 실시간 NAV가 실제 NAV와 다를 수도 있나요?": "F008",
            "기초지수 수익률과 ETF 수익률 차이는 왜 생기나요?": "F010",
            "매수호가와 매도호가를 제시하는 사람은 누구인가요?": "F013",
            "시장가로 사는 것과 지정가 주문은 어떻게 달라요?": "F026",
            "퇴직연금에서 레버리지 ETF를 살 수 있나요?": "F031",
            "분배락일에 처음 사면 이번 분배금을 받나요?": "F035",
            "채권 ETF의 YTM이 확정 수익률인가요?": "F043",
        }
        with patch("faq_agent.search_faq") as tool:
            for question, expected_id in cases.items():
                with self.subTest(question=question):
                    response = run_faq_agent(question)
                    self.assertTrue(response["success"])
                    self.assertEqual(response["results"][0]["faq_id"], expected_id)
            tool.invoke.assert_not_called()

    def test_router_passes_original_question_and_faq_returns_sources(self):
        question = "ETF와 주식은 어떻게 달라?"
        row = {
            "faq_id": 10,
            "answer": "테스트 답변",
            "source_url": "https://example.org/faq",
            "match_score": 0.8,
        }
        client = Mock()
        client.responses.create.return_value.output_text = (
            '{"routes":["faq"],"etf_name":"none"}'
        )
        with patch("agent_tools.search_faq_vectors", return_value=[row]) as search:
            route = route_question(question, client)
            self.assertEqual(route, {"routes": ["faq"], "etf_name": "none"})
            self.assertEqual(client.responses.create.call_args.kwargs["input"], question)
            response = run_faq_agent(question)

        search.assert_called_once_with(question)
        self.assertTrue(response["success"])
        self.assertEqual(response["results"], [row])
        self.assertEqual(response["sources"], [{"faq_id": 10, "source_url": row["source_url"]}])

    def test_no_results(self):
        with patch("agent_tools.search_faq_vectors", return_value=[]):
            response = run_faq_agent("질문")
        self.assertEqual(response, {
            "success": False,
            "message": "관련 FAQ를 찾지 못했습니다.",
            "results": [],
            "sources": [],
            "error_type": "faq_not_found",
        })

    def test_service_errors_do_not_expose_exception_details(self):
        for dependency in ("embed_texts", "get_database_connection"):
            with self.subTest(dependency=dependency):
                with patch("src.services.vector_search.embed_texts", return_value=[[0.1]]):
                    with patch(
                        f"src.services.vector_search.{dependency}",
                        side_effect=RuntimeError("private-connection-detail"),
                    ):
                        with self.assertLogs("agent_tools", level="ERROR") as logs:
                            response = run_faq_agent("질문")
                self.assertEqual(response, {
                    "success": False,
                    "message": (
                        "FAQ 검색 서비스를 사용할 수 없습니다. PostgreSQL 실행 상태와 "
                        ".env의 OpenAI·DB 설정을 확인해 주세요."
                    ),
                    "results": [],
                    "sources": [],
                    "error_type": "faq_unavailable",
                })
                self.assertNotIn("private-connection-detail", str(logs.output))

    def test_invalid_questions_skip_tool(self):
        with patch("faq_agent.search_faq") as tool:
            for question in (None, "  ", "가" * 1001):
                with self.subTest(question_type=type(question)):
                    response = run_faq_agent(question)
                    self.assertFalse(response["success"])
                    self.assertEqual(response["message"], "질문을 1~1000자로 입력해 주세요.")
            tool.invoke.assert_not_called()

    def test_malformed_tool_response_is_handled(self):
        with patch("faq_agent.search_faq") as tool:
            tool.invoke.return_value = "invalid JSON"
            response = run_faq_agent("질문")
        self.assertFalse(response["success"])
        self.assertEqual(response["results"], [])
        self.assertEqual(response["sources"], [])
