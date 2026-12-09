"""Instruction contract checks; these do not measure real-model behavior."""

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def read_doc(relative_path: str) -> str:
    return (ROOT / relative_path).read_text(encoding="utf-8")


class CoreModeInterviewTests(unittest.TestCase):
    def test_host_compat_has_no_core_round_cap(self) -> None:
        host = read_doc("skills/gx-design/HOST-COMPAT.md")
        self.assertNotIn("1라운드 4슬롯", host)
        self.assertNotIn("2라운드를 열지 않는다", host)
        self.assertIn("frontier가 빌 때까지", host)
        self.assertIn("그만, 진행해", host)

    def test_brief_interview_core_clause_matches_full(self) -> None:
        brief = read_doc("skills/gx-design/BRIEF-INTERVIEW.md")
        clause = brief.split("## 핵심 모드 조항", 1)[1].split("\n## ", 1)[0]
        self.assertIn("인터뷰 절차는 모드와 무관하게 동일하다", clause)
        self.assertNotIn("라운드를 1회로 제한", clause)
        self.assertNotIn("핵심 여정은 묻지 않고", brief)

    def test_skills_do_not_cap_core_interview(self) -> None:
        for relative_path in (
            "skills/gx-design/SKILL.md",
            "skills/gx-redesign/SKILL.md",
            "skills/gx-redesign/REDESIGN-INTERVIEW.md",
        ):
            text = read_doc(relative_path)
            with self.subTest(path=relative_path):
                self.assertNotIn("1라운드로 제한", text)
                self.assertNotIn("라운드는 1회로 제한", text)
                self.assertIn("frontier가 빌 때까지", text)
        for relative_path in ("skills/gx-design/SKILL.md", "skills/gx-redesign/SKILL.md"):
            with self.subTest(path=relative_path):
                self.assertIn("핵심 모드라서 질문을 줄이고 [가정]으로 채웠다", read_doc(relative_path))

    def test_readme_does_not_promise_single_round(self) -> None:
        readme = read_doc("README.md")
        self.assertNotIn("인터뷰 1라운드", readme)
        self.assertNotIn("(전체 모드 기준)", readme)

    def test_core_does_not_force_a_new_direction_on_an_already_chosen_task(self) -> None:
        for relative_path, heading in (
            ("skills/gx-design/SKILL.md", "## 단계 2 — Strategy"),
            ("skills/gx-redesign/SKILL.md", "## 단계 3 — 개선 전략"),
        ):
            strategy = read_doc(relative_path).split(heading, 1)[1].split("\n## ", 1)[0]
            core = strategy.split("**핵심 모드**:", 1)[1]
            with self.subTest(path=relative_path):
                self.assertIn("방향 비교가 필요", core)
                self.assertIn("재사용", core)
                self.assertIn("RUN-BUDGET", core)

    def test_default_route_loads_only_references_needed_for_the_request(self) -> None:
        for relative_path in ("skills/gx-design/SKILL.md", "skills/gx-redesign/SKILL.md"):
            doc = read_doc(relative_path)
            with self.subTest(path=relative_path):
                mode = doc.split("## 모드 결정", 1)[1].split("\n## ", 1)[0]
                self.assertIn("기본은 핵심 모드", mode)
                self.assertIn("해당 단계만", mode)
                self.assertIn("## 시작 분기와 읽기 지도", doc)
                routing = doc.split("## 시작 분기와 읽기 지도", 1)[1].split("\n## ", 1)[0]
                self.assertIn("미확정 핵심 의도가 있을 때만", routing)
                self.assertIn("방향이 열려 있거나 후보 비교를 요청한 경우", routing)
                self.assertIn("대상과 필요한 의존 자료만", routing)
        host = read_doc("skills/gx-design/HOST-COMPAT.md")
        self.assertIn("변경되지 않은 세션에서는 한 번", host)

    def test_small_work_uses_progressive_discovery_instead_of_whole_project_inventory(self) -> None:
        for relative_path in ("skills/gx-design/BRIEF-INTERVIEW.md", "skills/gx-redesign/REDESIGN-INTERVIEW.md"):
            doc = read_doc(relative_path)
            with self.subTest(path=relative_path):
                self.assertIn("점진적으로", doc)
                self.assertIn("필요한 의존", doc)
                self.assertNotIn("outputs/ 전체", doc)
                self.assertNotIn("전수 수행", doc)

    def test_core_direction_count_is_one_plus_a_real_comparison_when_needed(self) -> None:
        doc = read_doc("skills/gx-design/DESIGN-IT-TWICE.md")
        self.assertIn("추천 스케치 1안", doc)
        self.assertIn("비교 1안", doc)
        self.assertIn("후보 수 미지정 · 전체 모드", doc)
        self.assertIn("사용자 지정이 모드 기본값에 우선", doc)
        self.assertIn("실질적으로 다른", doc)
        self.assertNotIn("스케치 3안**에서", doc)


if __name__ == "__main__":
    unittest.main()
