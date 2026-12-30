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


if __name__ == "__main__":
    unittest.main()
