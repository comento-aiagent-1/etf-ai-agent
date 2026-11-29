import unittest
from unittest.mock import Mock, patch

from agent_tools import search_faq
from faq_agent import (
    find_local_faq,
    is_follow_up_already_asked,
    recommend_follow_up_questions,
    run_faq_agent,
)
from orchestrator import route_question


class FaqAgentTest(unittest.TestCase):
    def test_follow_up_questions_use_verified_faq_and_skip_questions_already_asked(self):
        suggestions = recommend_follow_up_questions(
            "ETF란 무엇인가요?",
            "ETF는 거래소에 상장되어 주식처럼 거래되는 펀드입니다.",
            "초급",
            conversation_history=[
                {"role": "user", "content": "ETF와 주식은 어떻게 다른가요?"},
            ],
        )

        self.assertGreaterEqual(len(suggestions), 1)
        self.assertLessEqual(len(suggestions), 4)
        self.assertNotIn("ETF란 무엇인가요?", suggestions)
        self.assertNotIn("ETF와 주식은 어떻게 다른가요?", suggestions)
        self.assertNotIn("ETF는 어떤 상품인가요?", suggestions)
        self.assertEqual(len(suggestions), len(set(suggestions)))

    def test_follow_up_questions_reflect_level_and_successful_product_routes(self):
        basic_context = [
            {"category": "기본개념", "question": "ETF가 무엇인가요?"},
            {"category": "가격정보", "question": "ETF의 가격 지표는 무엇인가요?"},
        ]
        beginner = recommend_follow_up_questions(
            "이 ETF는 뭐예요?",
            "상품의 기본 내용을 설명합니다.",
            "입문",
            faq_results=basic_context,
        )
        advanced = recommend_follow_up_questions(
            "이 ETF는 뭐예요?",
            "상품의 기본 내용을 설명합니다.",
            "고급",
            faq_results=basic_context,
        )
        product = recommend_follow_up_questions(
            "KODEX 200 상품정보를 알려주세요.",
            "KODEX 200 상품정보를 확인했습니다.",
            "중급",
            available_routes={"product"},
            product_name="KODEX 200",
        )

        self.assertNotEqual(beginner, advanced)
        self.assertGreaterEqual(len(product), 1)
        self.assertLessEqual(len(product), 4)
        self.assertTrue(all("KODEX 200" in question for question in product))
        self.assertEqual(len(product), len(set(product)))

    def test_follow_up_visibility_prevents_replaying_a_selected_question(self):
        history = [
            {"role": "user", "content": "KODEX 200의 최근 뉴스를 알려주세요."},
            {"role": "assistant", "content": "뉴스 자료를 확인했습니다."},
        ]

        self.assertTrue(
            is_follow_up_already_asked("KODEX 200의 최근 뉴스를 알려주세요.", history)
        )
        self.assertFalse(
            is_follow_up_already_asked("KODEX 200의 관련 공시를 확인해 주세요.", history)
        )

    def test_exact_faq_question_uses_local_answer_without_vector_api(self):
        with patch("agent_tools.search_faq_vectors") as search:
            response = run_faq_agent("ETF란 무엇인가요?")

        search.assert_not_called()
        self.assertTrue(response["success"])
        self.assertEqual(response["results"][0]["faq_id"], "F001")
        self.assertTrue(response["results"][0]["answer"])
        self.assertTrue(response["sources"][0]["source_url"])

    def test_compound_question_is_not_treated_as_an_exact_local_faq(self):
        self.assertIsNone(
            find_local_faq(
                "ETF란 무엇인가요? 그리고 KODEX 200의 최근 종가도 알려주세요."
            )
        )

    def test_stock_traded_fund_question_is_enriched_for_semantic_search(self):
        question = "주식처럼 사고팔 수 있는 펀드가 뭐야?"
        expected = (
            f"{question} ETF 상장지수펀드 "
            "거래소에 상장되어 주식처럼 거래되는 펀드"
        )
        with patch("agent_tools.search_faq_vectors", return_value=[]) as search:
            search_faq.invoke({"user_question": question})
        search.assert_called_once_with(expected)

    def test_unrelated_faq_query_is_not_enriched(self):
        question = "ETF 총보수란 무엇인가요?"
        with patch("agent_tools.search_faq_vectors", return_value=[]) as search:
            search_faq.invoke({"user_question": question})
        search.assert_called_once_with(question)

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
