"""compare-pick rules: when the page is made, when it is left out, and how that is reported.

Instruction-structure checks only. Whether a real model follows them is covered by
the evaluation scenarios (T24, T25, T30), not by these string checks.
"""

import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills/gx-design"
COMPARE = SKILL / "COMPARE-PICK.md"
FLOW_REDESIGN = SKILL / "FLOW-REDESIGN.md"
HOST = SKILL / "HOST-COMPAT.md"
SCENARIOS = ROOT / "evals/dialogue-scenarios"


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def section(document: str, heading: str) -> str:
    return document.split(heading, 1)[1].split("\n## ", 1)[0]


def scenario(prefix: str) -> dict:
    return json.loads(read(next(SCENARIOS.glob(prefix + "-*.json"))))


class ComparePageTriggerTests(unittest.TestCase):
    """The page used to vanish whenever the user delegated judgement. It must not."""

    def test_delegated_judgement_still_gets_a_compare_page(self):
        apply = section(read(COMPARE), "## 1. 적용")
        self.assertIn("판단을 맡겼어도", apply)
        self.assertNotIn("판단을 맡겼으면 페이지를 만들지 않고", apply)
        selection = section(read(FLOW_REDESIGN), "## 사용자 선택")
        self.assertIn("판단을 맡겼어도", selection)
        self.assertNotIn("요청이나 위임이 있으면", selection)

    def test_only_an_explicit_request_leaves_the_page_out(self):
        phrase = "비교 없이 진행하라고 분명히 말했을 때만"
        self.assertIn(phrase, section(read(COMPARE), "## 1. 적용"))
        self.assertIn(phrase, section(read(FLOW_REDESIGN), "## 사용자 선택"))

    def test_a_page_that_was_not_made_is_named_in_the_report(self):
        apply = section(read(COMPARE), "## 1. 적용")
        self.assertIn("`비교 페이지: 만들지 않음`", apply)
        for reason in ("조건에 해당하는 변경 없음", "값을 지정한 변경뿐", "비교 없이 진행 요청"):
            with self.subTest(reason=reason):
                self.assertIn(reason, apply)
        self.assertIn("요청하면 만든다", apply)
        self.assertIn("사유", section(read(FLOW_REDESIGN), "## 사용자 선택"))

    def test_delegation_case_is_registered_for_evaluation(self):
        case = scenario("T30")
        self.assertEqual(case["skill"], "gx-design")
        self.assertEqual(case["validation_status"], "unexecuted-model-acceptance")
        self.assertTrue(any("판단을 맡겼어도" in item for item in case["expected"]))
        skipped = scenario("T25")
        self.assertFalse(any("위임으로 기록하고 전후 요약" in item for item in skipped["review_cases"]))
        self.assertTrue(any("만들지 않은 사유" in item for item in skipped["expected"]))


class ViewOnlyComparisonTests(unittest.TestCase):
    """A request to see the before and after, with nothing to choose, has its own page."""

    def test_comparison_without_a_pick_uses_the_view_only_page(self):
        compare = read(COMPARE)
        self.assertIn("보기 전용 페이지", section(compare, "## 1. 적용"))
        self.assertIn("--view-only", section(compare, "## 3. 페이지 제작"))
        self.assertIn("보기 전용", section(compare, "## 4. 페이지 명세"))
        self.assertNotIn("전후 캡처 시트", compare)

    def test_view_only_page_is_handed_over_without_waiting_for_an_answer(self):
        host = section(read(HOST), "## 비교 페이지 게시와 선택 수집")
        self.assertIn("보기 전용 페이지", host)
        self.assertIn("응답을 기다리지 않는다", host)
        self.assertIn("제출로 끝나지 않으므로", host)


class DeliveryTests(unittest.TestCase):
    """A page that was built but never reached the user is the failure these rules close."""

    def setUp(self):
        self.host = section(read(HOST), "## 비교 페이지 게시와 선택 수집")

    def test_route_follows_where_the_user_is_not_which_product_runs(self):
        for term in ("사용자가 이 컴퓨터의 브라우저를 열 수 있", "원격", "링크로 받겠다고"):
            with self.subTest(term=term):
                self.assertIn(term, self.host)
        self.assertNotIn("**Codex 또는 아티팩트 도구가 없는 호스트:**", self.host)
        self.assertNotIn("**Claude Code에서 아티팩트 게시", self.host)

    def test_a_blocked_route_moves_on_and_says_which_one_was_used(self):
        self.assertIn("다음 경로로 넘어간다", self.host)
        self.assertIn("어느 경로로 전달했는지", self.host)
        self.assertIn("전달하지 않은 채 작업을 마치지 않는다", self.host)

    def test_publishing_is_asked_once_and_remembered(self):
        self.assertIn("처음 게시하기 전에 한 번 묻고", self.host)
        self.assertIn("다음 차수에 재사용", self.host)
        self.assertIn("판단할 수 없으면", self.host)

    def test_local_server_tells_the_host_when_the_answer_arrives(self):
        self.assertIn("--exit-on-submit", self.host)


class CaptureEffortTests(unittest.TestCase):
    """Capturing was heavy enough that the user once asked for text instead."""

    def test_crops_come_from_selectors_before_measuring_by_eye(self):
        capture = section(read(COMPARE), "## 2. 촬영과 자르기")
        self.assertIn("--box", capture)
        self.assertIn("눈금", capture)

    def test_several_captures_share_one_browser(self):
        capture = section(read(COMPARE), "## 2. 촬영과 자르기")
        self.assertIn("--shots", capture)
        self.assertIn("브라우저를 한 번만", capture)
        self.assertIn("--shots", section(read(COMPARE), "## 3. 페이지 제작"))

    def test_an_item_words_can_explain_needs_no_picture(self):
        capture = section(read(COMPARE), "## 2. 촬영과 자르기")
        self.assertIn("글로 충분한 항목", capture)
        self.assertIn("images: []", capture)


if __name__ == "__main__":
    unittest.main()
