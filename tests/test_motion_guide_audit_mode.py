import json
import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
TARGET_VERSION = "0.17.0"
ENTRY = "skills/gx-design/SKILL.md"
NEW_FLOW = "skills/gx-design/FLOW-NEW.md"
AUDIT_FLOW = "skills/gx-design/FLOW-AUDIT.md"
REDESIGN_FLOW = "skills/gx-design/FLOW-REDESIGN.md"
REDESIGN_INTERVIEW = "skills/gx-design/REDESIGN-INTERVIEW.md"
NAMED_CLAUDE_AGENTS = ("design-researcher", "design-strategist", "creative-producer")


def read_doc(relative_path: str) -> str:
    return (ROOT / relative_path).read_text(encoding="utf-8")


def assert_terms(
    testcase: unittest.TestCase,
    text: str,
    terms: tuple[str, ...],
) -> None:
    for term in terms:
        with testcase.subTest(term=term):
            testcase.assertIn(term, text)


# 스펙 §4 필수 앵커 문자열 (docs/superpowers/specs/2026-10-15-motion-guide-audit-mode-design.md)
ANCHORS = {
    "skills/gx-design/MOTION.md": (
        "## A. UI 인터랙션",
        "## B. 모션 그래픽·영상",
        "## C. 모션 점검 출력",
        "cubic-bezier(0.23, 1, 0.32, 1)",
        "scale(0.97)",
        "(hover: hover) and (pointer: fine)",
        "ease-in",
        "프레임",
        "안전영역",
        "Before(전) | After(후) | Why(이유)",
    ),
    "skills/gx-design/VISUAL-CRAFT.md": ("MOTION.md", "1–3", "8–10", "프리미엄 프리셋"),
    "skills/gx-design/VISUAL-QUALITY.md": ("polish", "핵심 여정", "컨택트 시트", "@playwright/mcp@latest"),
    "skills/gx-design/BRIEF-INTERVIEW.md": ("요청 해석 카드", "피할 것", "핵심 여정"),
    "skills/gx-design/DESIGN-IT-TWICE.md": ("다이얼", "모션 범위"),
    AUDIT_FLOW: ("점검 전용", "보고로 완료", "MOTION.md"),
    "skills/gx-design/DESIGN-TONE-ANCHOR.md": ("awesome-design-md",),
    "skills/creative-production/SKILL.md": ("MOTION.md", "fps"),
    "skills/creative-review/SKILL.md": ("MOTION.md",),
    "README.md": ("MOTION.md", "점검 전용"),
}

MOTION_CONSUMERS = (
    "skills/gx-design/VISUAL-CRAFT.md",
    "skills/gx-design/VISUAL-QUALITY.md",
    "skills/creative-production/SKILL.md",
    "skills/creative-review/SKILL.md",
    NEW_FLOW,
    AUDIT_FLOW,
    REDESIGN_FLOW,
)


class MotionGuideAnchorTests(unittest.TestCase):
    def test_spec_anchor_strings_are_present(self) -> None:
        for relative_path, terms in ANCHORS.items():
            with self.subTest(path=relative_path):
                self.assertTrue((ROOT / relative_path).exists(), f"{relative_path} must exist")
                assert_terms(self, read_doc(relative_path), terms)


class MotionDeliveryTests(unittest.TestCase):
    def test_motion_guide_is_linked_from_consumers(self) -> None:
        link = re.compile(r"\]\((?:\.\./gx-design/|\./)?MOTION\.md(?:#[^)]*)?\)")
        for relative_path in MOTION_CONSUMERS:
            with self.subTest(path=relative_path):
                self.assertRegex(read_doc(relative_path), link)

    def test_motion_guide_separates_ui_and_video_rules(self) -> None:
        text = read_doc("skills/gx-design/MOTION.md")
        ui = text.index("## A. UI 인터랙션")
        video = text.index("## B. 모션 그래픽·영상")
        review = text.index("## C. 모션 점검 출력")
        self.assertLess(ui, video)
        self.assertLess(video, review)

    def test_flow_contracts_for_join_points_questions_and_codex_entry(self) -> None:
        audit = read_doc(AUDIT_FLOW)
        self.assertIn("보고로 완료", audit)
        self.assertNotIn("진단 보고와 이어가기 게이트는 같은 메시지", audit)
        self.assertIn("고치지 말고", read_doc(ENTRY))

        brief = read_doc("skills/gx-design/BRIEF-INTERVIEW.md")
        self.assertRegex(brief, r"핵심 여정.{0,200}\[가정\]")
        self.assertIn("피할 것", brief)
        self.assertIn("톤 자료", brief)

        self.assertIn("마케팅 페이지의 스크롤 연출", read_doc("skills/gx-design/MOTION.md"))
        self.assertIn("마케팅 페이지의 스크롤 연출", read_doc("skills/gx-design/VISUAL-CRAFT.md"))
        self.assertIn("1A, 2C", read_doc("skills/gx-design/HOST-COMPAT.md"))
        manifest = json.loads(read_doc(".codex-plugin/plugin.json"))
        default_prompt = manifest["interface"]["defaultPrompt"]
        self.assertIn("$gx-design", default_prompt)
        self.assertNotIn("$gx-redesign", default_prompt)


class ReadFailureAndSlotContractTests(unittest.TestCase):
    SLOT_TABLE_HEADER = "| 흐름 | 질문할 때 | 우선순위 |"

    def test_host_compat_defines_read_failure_and_slot_table(self) -> None:
        host = read_doc("skills/gx-design/HOST-COMPAT.md")
        self.assertIn("## 참조 파일 읽기 실패", host)
        self.assertIn("### 질문 슬롯 산정표", host)
        self.assertIn(self.SLOT_TABLE_HEADER, host)
        self.assertEqual(host.count(self.SLOT_TABLE_HEADER), 1)

    def test_both_skills_point_to_read_failure_section(self) -> None:
        entry = read_doc(ENTRY)
        self.assertIn("HOST-COMPAT.md#참조-파일-읽기-실패", entry)
        self.assertIn("지침을 못 읽었으니 일단 시안부터", entry)
        for relative_path in (NEW_FLOW, REDESIGN_FLOW):
            text = read_doc(relative_path)
            with self.subTest(path=relative_path):
                self.assertIn("HOST-COMPAT.md#참조-파일-읽기-실패", text)
                stage0 = text.split("## 단계 0", 1)[1].split("\n## ", 1)[0]
                self.assertIn("참조 파일 읽기 실패", stage0)

    def test_redesign_polish_contract(self) -> None:
        redesign = read_doc(REDESIGN_FLOW)
        self.assertNotIn("2·3을 고른 뒤", redesign)
        for term in ("polish 경로 계약", "지적 항목 외 전부", "재질문하지 않는다", "진단 ID"):
            with self.subTest(term=term):
                self.assertIn(term, redesign)

    def test_interviews_reference_slot_table(self) -> None:
        for relative_path in (
            "skills/gx-design/BRIEF-INTERVIEW.md",
            REDESIGN_INTERVIEW,
            REDESIGN_FLOW,
        ):
            text = read_doc(relative_path)
            with self.subTest(path=relative_path):
                self.assertRegex(text, r"\]\((?:\.\./gx-design/)?HOST-COMPAT\.md#질문-슬롯-산정표\)")
                self.assertNotIn("최대 4문항", text)

    def test_readme_scope_rule_matches_redesign(self) -> None:
        readme = read_doc("README.md")
        self.assertNotIn("점검·테스트만 원하면", readme)
        self.assertIn("점검 전용", readme)
        self.assertIn("이미 받은 브리프", readme)


class ActiveSkillHostCompatTests(unittest.TestCase):
    FORBIDDEN = ("AskUserQuestion", "multiSelect", "preview를 쓴다", "WebSearch")

    def test_forbidden_host_specific_strings_are_absent(self) -> None:
        for path in sorted((ROOT / "skills").rglob("*.md")):
            text = path.read_text(encoding="utf-8")
            for term in self.FORBIDDEN:
                with self.subTest(path=path.relative_to(ROOT), term=term):
                    self.assertNotIn(term, text)

    def test_no_named_agents_or_fixed_models_in_skills(self) -> None:
        agent_pattern = re.compile(rf"(?i)\b(?:{'|'.join(NAMED_CLAUDE_AGENTS)})\b")
        model_pattern = re.compile(r"(?im)^\s*model\s*:\s*(?:haiku|sonnet|opus)\s*$")
        for path in sorted((ROOT / "skills").rglob("*.md")):
            text = path.read_text(encoding="utf-8")
            with self.subTest(path=path.relative_to(ROOT)):
                self.assertIsNone(agent_pattern.search(text))
                self.assertIsNone(model_pattern.search(text))


class UserGuideSurfaceTests(unittest.TestCase):
    def test_readme_examples_show_both_hosts(self) -> None:
        text = read_doc("README.md")
        assert_terms(
            self,
            text,
            (
                "/gx-design:gx-design",
                "$gx-design",
                "MIT",
                "Apache-2.0",
            ),
        )

    def test_site_explains_the_single_entrypoint_for_both_hosts(self) -> None:
        text = read_doc("site/index.html")
        assert_terms(self, text, ("/gx-design:gx-design", "$gx-design"))
        self.assertNotIn("gx-redesign", text)


class VersionTests(unittest.TestCase):
    def test_plugin_versions_are_target(self) -> None:
        claude = json.loads(read_doc(".claude-plugin/plugin.json"))
        codex = json.loads(read_doc(".codex-plugin/plugin.json"))
        self.assertEqual(claude["version"], TARGET_VERSION)
        self.assertEqual(codex["version"].split("+", 1)[0], TARGET_VERSION)
        marketplace = json.loads(read_doc(".claude-plugin/marketplace.json"))
        for plugin in marketplace.get("plugins", []):
            if "version" in plugin:
                with self.subTest(plugin=plugin.get("name")):
                    self.assertEqual(plugin["version"], TARGET_VERSION)


if __name__ == "__main__":
    unittest.main()
