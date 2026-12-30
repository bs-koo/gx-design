"""Unified entry contract: one callable gx-design skill routes new, redesign, polish and audit work.

Instruction-structure checks only. Whether a real model takes the right route is
covered by the evaluation scenarios, not by these string checks.
"""

import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills/gx-design"
ENTRY = SKILL / "SKILL.md"
ALIAS = ROOT / "skills/gx-redesign/SKILL.md"
FLOW_NEW = SKILL / "FLOW-NEW.md"
FLOW_AUDIT = SKILL / "FLOW-AUDIT.md"
FLOW_REDESIGN = SKILL / "FLOW-REDESIGN.md"
FLOWS = (FLOW_NEW, FLOW_AUDIT, FLOW_REDESIGN)
SHARED_HEADINGS = ("## 경로 판정", "## 모드 결정", "## 기록 위치", "## 위임 규칙", "## 단계 보고")
SCENARIO_DIRS = ("dialogue-scenarios", "anti-tell-scenarios", "scenarios")


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def section(document: str, heading: str) -> str:
    return document.split(heading, 1)[1].split("\n## ", 1)[0]


def frontmatter(path: Path) -> dict:
    lines = read(path).splitlines()
    closing = next(i for i, line in enumerate(lines[1:], 1) if line.strip() == "---")
    fields = {}
    for line in lines[1:closing]:
        key, separator, value = line.partition(":")
        if separator:
            fields[key.strip()] = value.strip().strip("\"'")
    return fields


def heading_lines(document: str) -> list:
    return [line for line in document.splitlines() if line.startswith("## ")]


class UnifiedEntryStructureTests(unittest.TestCase):
    def test_flow_files_exist_and_interview_moved_into_the_single_skill(self):
        for path in FLOWS:
            with self.subTest(path=path.name):
                self.assertTrue(path.is_file())
        self.assertTrue((SKILL / "REDESIGN-INTERVIEW.md").is_file())
        self.assertFalse((ROOT / "skills/gx-redesign/REDESIGN-INTERVIEW.md").exists())

    def test_alias_keeps_the_old_name_without_any_procedure(self):
        alias = read(ALIAS)
        self.assertIn("](../gx-design/SKILL.md)", alias)
        self.assertNotIn("## 단계", alias)
        self.assertNotIn("## 모드 결정", alias)
        self.assertLessEqual(len(alias.splitlines()), 25)
        fields = frontmatter(ALIAS)
        self.assertEqual(fields.get("disable-model-invocation"), "true")
        self.assertIn("gx-design", fields["description"])

    def test_entry_description_covers_new_and_existing_design_requests(self):
        description = frontmatter(ENTRY)["description"]
        for trigger in ("만들어줘", "낡았다", "AI 티", "점검", "개선"):
            with self.subTest(trigger=trigger):
                self.assertIn(trigger, description)
        self.assertNotIn("<", description)
        self.assertNotIn("gx-redesign", description)
        self.assertLessEqual(len(description), 500)

    def test_route_table_maps_four_routes_to_flow_files(self):
        routing = section(read(ENTRY), "## 경로 판정")
        rows = [line for line in routing.splitlines() if line.startswith("|")]
        for label, target in (
            ("점검 전용", "FLOW-AUDIT.md"),
            ("부분 다듬기", "FLOW-REDESIGN.md"),
            ("리디자인", "FLOW-REDESIGN.md"),
            ("신규", "FLOW-NEW.md"),
        ):
            with self.subTest(route=label):
                row = next(line for line in rows if f"| {label} |" in line)
                self.assertIn(f"]({target}", row)
        for obligation in ("산출물마다 경로", "호출한 이름", "독립 질문", "승인 재사용"):
            with self.subTest(obligation=obligation):
                self.assertIn(obligation, routing)

    def test_read_only_audit_guard_is_loaded_before_any_flow_file(self):
        entry = read(ENTRY)
        self.assertIn("점검 전용에서는 대상 원본을 수정하지 않는다", section(entry, "## 경로 판정"))
        self.assertIn("점검 전용인데 새 수정 요청 없이 대상 파일을 수정했다", section(entry, "## Red Flags"))

    def test_shared_contracts_have_exactly_one_home(self):
        entry_headings = heading_lines(read(ENTRY))
        for heading in SHARED_HEADINGS:
            with self.subTest(heading=heading):
                self.assertEqual(sum(1 for line in entry_headings if line.startswith(heading)), 1)
        self.assertEqual(sum(1 for line in entry_headings if line.startswith("## Red Flags")), 1)
        self.assertFalse(any(line.startswith("## 단계 0") for line in entry_headings))
        for path in FLOWS:
            flow_headings = heading_lines(read(path))
            for heading in ("## 모드 결정", "## 위임 규칙", "## 단계 보고", "## Red Flags", "## 기록 위치"):
                with self.subTest(path=path.name, heading=heading):
                    self.assertFalse(any(line.startswith(heading) for line in flow_headings))

    def test_flows_keep_their_stages_and_point_back_to_the_entry(self):
        expected = {
            FLOW_NEW: ("## 단계 0 — 브리프 인터뷰", "## 단계 2 — Strategy", "## 단계 5 — 요청 결과물 완성"),
            FLOW_AUDIT: ("## 단계 1 — 진단 (Audit)", "## 점검 전용 범위 — 보고로 완료"),
            FLOW_REDESIGN: (
                "## 단계 0 — 자산 인벤토리",
                "## 특정 지적·부분 다듬기",
                "polish 경로 계약",
                "## 단계 3 — 개선 전략",
                "## 사용자 선택 — 제작 뒤, 검수 앞",
                "## 단계 6 — 요청 결과물 완성",
            ),
        }
        for path, terms in expected.items():
            text = read(path)
            with self.subTest(path=path.name):
                self.assertIn("](SKILL.md", text)
                for term in terms:
                    self.assertIn(term, text)
        self.assertIn("](FLOW-AUDIT.md#단계-1--진단-audit)", read(FLOW_REDESIGN))
        self.assertIn("](FLOW-REDESIGN.md", read(FLOW_AUDIT))

    def test_no_cross_skill_links_remain_inside_the_unified_skill(self):
        for path in sorted(SKILL.rglob("*.md")):
            text = read(path)
            with self.subTest(path=path.relative_to(ROOT).as_posix()):
                self.assertNotIn("](../gx-design/", text)
                self.assertNotIn("../gx-redesign/", text)
        for path in sorted((ROOT / "skills").rglob("*.md")):
            with self.subTest(path=path.relative_to(ROOT).as_posix()):
                self.assertNotIn("gx-redesign 스킬을 로드", read(path))

    def test_entry_stays_small_enough_to_route_before_reading_a_flow(self):
        self.assertLessEqual(len(read(ENTRY).splitlines()), 110)


class UnifiedEntrySurfaceTests(unittest.TestCase):
    def test_codex_default_prompt_names_the_single_entry(self):
        manifest = json.loads(read(ROOT / ".codex-plugin/plugin.json"))
        prompt = manifest["interface"]["defaultPrompt"]
        self.assertIn("$gx-design", prompt)
        self.assertNotIn("$gx-redesign", prompt)

    def test_readme_and_site_commands_use_the_single_entry(self):
        for relative in ("README.md", "site/index.html"):
            text = read(ROOT / relative)
            with self.subTest(path=relative):
                self.assertIn("/gx-design:gx-design", text)
                self.assertIn("$gx-design", text)
                self.assertLessEqual(text.count("/gx-design:gx-redesign"), 1)
                self.assertLessEqual(text.count("$gx-redesign"), 1)

    def test_eval_scenarios_invoke_the_single_entry(self):
        for folder in SCENARIO_DIRS:
            for path in sorted((ROOT / "evals" / folder).glob("*.json")):
                with self.subTest(path=path.name):
                    self.assertEqual(json.loads(read(path))["skill"], "gx-design")

    def test_routing_acceptance_cases_are_registered(self):
        cases = {path.name.split("-", 1)[0]: json.loads(read(path))
                 for path in (ROOT / "evals/dialogue-scenarios").glob("T2[6-9]-*.json")}
        self.assertEqual(set(cases), {"T26", "T27", "T28", "T29"})
        for case_id, case in cases.items():
            with self.subTest(case=case_id):
                self.assertEqual(case["validation_status"], "unexecuted-model-acceptance")
                self.assertTrue(any("경로" in item for item in case["expected"]))


class AuditFindingFixTests(unittest.TestCase):
    """Contradictions and gaps reported by the 2026-12-29 audit runs."""

    def test_record_location_and_simple_work_are_defined_once(self):
        record = section(read(ENTRY), "## 기록 위치")
        for term in ("단순 작업", "결과 로그 하나", "사용자가 지정한 위치", "다단계 전체 작업"):
            with self.subTest(term=term):
                self.assertIn(term, record)

    def test_open_but_delegated_direction_has_a_route(self):
        routing = section(read(FLOW_NEW), "## 시작 분기와 읽기 지도")
        self.assertIn("방향이 열려 있지만 판단을 위임", routing)
        self.assertIn("추천 1안", routing)

    def test_polish_diagnosis_is_scoped_to_the_request(self):
        diagnosis = section(read(FLOW_AUDIT), "## 단계 1 — 진단 (Audit)")
        self.assertIn("부분 다듬기는 요청 범위와 직접 관련된 항목만", diagnosis)

    def test_handoff_reading_condition_is_the_same_everywhere(self):
        condition = "실제 동작과 연출이 섞여"
        self.assertIn(condition, read(FLOW_NEW))
        self.assertIn(condition, read(ROOT / "skills/creative-production/SKILL.md"))

    def test_motion_summary_no_longer_forbids_colour_feedback(self):
        craft = read(SKILL / "VISUAL-CRAFT.md")
        self.assertNotIn("300ms 이하·transform·opacity만", craft)
        self.assertIn("색 전환", section(craft, "## 4. 모션 규칙"))

    def test_hero_guard_and_radius_rule_do_not_contradict_their_neighbours(self):
        self.assertIn("결정에 필요한 가격", read(SKILL / "ANTI-TELL-CHECKLIST.md"))
        self.assertIn("모든 요소에 같은 값", section(read(SKILL / "VISUAL-CRAFT.md"), "## 3. 일관성 잠금"))

    def test_independent_review_and_fix_budget_are_decidable(self):
        review = read(SKILL / "REVIEW-AXES.md")
        self.assertIn("승격 신호", section(review, "## 절차"))
        budget = section(read(SKILL / "RUN-BUDGET.md"), "## 단일 수정 예산")
        self.assertIn("필수 수용 조건 밖", budget)
        self.assertIn("남은 Minor", budget)

    def test_comparison_without_a_pick_and_capture_width_are_covered(self):
        compare = read(SKILL / "COMPARE-PICK.md")
        self.assertIn("보기 전용 페이지", compare)
        self.assertIn("지정한 폭", compare)

    def test_derived_values_and_zoom_fallback_are_stated(self):
        quality = read(SKILL / "UI-QUALITY.md")
        self.assertIn("이미 있는 데이터에서 계산한 값", quality)
        self.assertIn("절반 크기 뷰포트", quality)

    def test_detect_gate_discloses_download_and_records_version(self):
        gate = section(read(SKILL / "VISUAL-QUALITY.md"), "## detect 선택 게이트")
        self.assertIn("내려받아 실행", gate)
        self.assertIn("실행한 버전", gate)

    def test_default_look_calibration_matches_current_frontend_design(self):
        calibration = section(read(SKILL / "VISUAL-CRAFT.md"), "## 1. 안티-슬롭 캘리브레이션")
        for term in ("SaaS 카드 키트", "템플릿 장식", "토큰 계획"):
            with self.subTest(term=term):
                self.assertIn(term, calibration)


class VerificationRunFixTests(unittest.TestCase):
    """Gaps found when fresh agents ran the unified skill on 2026-12-29."""

    def test_look_at_this_requests_start_as_a_read_only_audit(self):
        routing = section(read(ENTRY), "## 경로 판정")
        audit_row = next(line for line in routing.splitlines() if "| 점검 전용 |" in line)
        self.assertIn("봐줘", audit_row)
        self.assertIn("수정 허용 여부만 불명확하면 점검 전용으로 시작", routing)
        scope = section(read(FLOW_AUDIT), "## 점검 범위 확정")
        for term in ("1차 점검", "후속 행동", "지정 없음"):
            with self.subTest(term=term):
                self.assertIn(term, scope)
        case = json.loads(read(ROOT / "evals/dialogue-scenarios/T28-unclear-edit-permission.json"))
        self.assertTrue(any("점검 전용" in item for item in case["expected"]))
        self.assertFalse(any("독립 질문" in item for item in case["expected"]))

    def test_mixed_requests_ask_shared_decisions_first(self):
        routing = section(read(ENTRY), "## 경로 판정")
        self.assertIn("공통 결정을 먼저 묻고", routing)
        self.assertIn("한 장에 산출물별 절", routing)

    def test_record_location_covers_waiting_no_edit_and_naming(self):
        record = section(read(ENTRY), "## 기록 위치")
        for term in ("응답을 기다리는 동안", "대화 맥락", "수정 금지 요청은 대상 원본에 적용", "작업 폴더", "프로젝트명"):
            with self.subTest(term=term):
                self.assertIn(term, record)

    def test_copy_fix_does_not_silently_add_behaviour(self):
        targeted = section(read(FLOW_REDESIGN), "## 특정 지적·부분 다듬기")
        for term in ("동작 변경", "사용자 결정", "그 한 가지만 확인", "점검과 수정을 한 번에 요청"):
            with self.subTest(term=term):
                self.assertIn(term, targeted)
        case = json.loads(read(ROOT / "evals/dialogue-scenarios/T29-audit-then-fix-request.json"))
        self.assertTrue(any("동작 변경" in item for item in case["expected"]))

    def test_compare_page_counts_independently_revertible_changes(self):
        phrase = "서로 독립적으로 되돌릴 수 있는 화면 변경이 2곳 이상"
        selection = section(read(FLOW_REDESIGN), "## 사용자 선택")
        compare = read(SKILL / "COMPARE-PICK.md")
        self.assertIn(phrase, selection)
        self.assertIn(phrase, compare)
        self.assertIn("함께 필요한 변경", selection)
        self.assertNotIn("화면 변경 ID가 2개 이상", read(FLOW_REDESIGN))
        self.assertNotIn("화면 변경 ID가 2개 이상", compare)
        self.assertIn("__pycache__", compare)

    def test_narrow_fixes_read_only_the_rules_in_scope(self):
        production = section(read(FLOW_REDESIGN), "## 단계 4 — 제작")
        self.assertNotIn("그래픽은 DESIGN-JUDGMENT.md도 제작 입력에 포함한다. 기존", production)
        self.assertIn("문구만 바꾸는 수정", production)
        self.assertIn("읽기 지도에 따라", read(ROOT / "skills/creative-production/SKILL.md"))

    def test_audit_flow_states_its_defaults(self):
        diagnosis = section(read(FLOW_AUDIT), "## 단계 1 — 진단 (Audit)")
        for term in ("화면에서 추정", "진단(제작 맥락 없음)", "범위 밖 관찰", "재현 조건"):
            with self.subTest(term=term):
                self.assertIn(term, diagnosis)


if __name__ == "__main__":
    unittest.main()
