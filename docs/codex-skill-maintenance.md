# gx-design Claude Code·Codex 유지보수

이 저장소의 여섯 스킬은 두 호스트에서 같은 디자인 절차와 산출물 계약을 사용합니다. Claude Code의 `agents/*.md`는 Claude 전용 설정입니다. Codex가 해당 frontmatter의 모델, 도구, 스킬 자동 로드를 해석한다고 가정하지 않습니다.

## 수정 순서

1. 수정할 `skills/<name>/SKILL.md`의 `name`, `description`, 참조 파일을 확인합니다. 새 스킬은 `skills/<name>/SKILL.md`에 두고 두 호스트의 스킬 목록에서 발견되는지 점검합니다.
2. 질문·승인·선택 문장을 바꾸면 [`HOST-COMPAT.md`](../skills/gx-design/HOST-COMPAT.md)를 따릅니다. Claude 전용 `AskUserQuestion` 호출 형식, 문항 수, `multiSelect`, `preview`를 필수 전제로 두지 않습니다. 현재 입력 도구가 제한되면 모든 선택지를 대화로 제시하고 필요한 답변을 기다립니다. 이미 받은 결정은 다시 묻지 않습니다.
3. 위임 문장을 바꾸면 역할, 입력 11항목, 산출 경로, 완료 기준, 주 에이전트 폴백을 확인합니다. `agents/*.md`의 이름이나 모델을 Codex의 필수 작업자로 요구하지 않습니다. 실제 위임 도구와 사용자·프로젝트 지시가 허용할 때만 역할을 맡깁니다.
4. 디자인 방법론을 바꾸면 해당 스킬과 참조 파일, 브리프·전략·제작·검수의 연결을 함께 확인합니다. 신규 제작의 2축 검수, 개선의 3축 검수, 실물 제작 경로 선택을 유지합니다.
5. 배포 기본 버전을 바꾸면 `.claude-plugin/plugin.json`과 `.codex-plugin/plugin.json`의 `name`과 기본 `version`을 맞춥니다. Codex의 `+codex.<cachebuster>` 접미사는 같은 기본 버전에서 로컬 캐시를 갱신할 때만 사용합니다.

UX/UI 방법론은 [UI-QUALITY.md](../skills/gx-design/UI-QUALITY.md)의 화면 목적·문구·예외·증거 기준과 [DESIGN-INTELLIGENCE.md](../skills/gx-design/DESIGN-INTELLIGENCE.md)의 선택적 검색을 연결합니다. 외부 스킬 설치·명령 실행을 필수 의존으로 만들지 않고, 검색 결과를 전달할 때도 역할별 도구 권한을 유지합니다.

## 자동 검증

### Codex 사용성 점검

- 스킬 description에 한국어 트리거 문구가 있고, 기본 프롬프트에 `$gx-design` 호출 예가 있는지 확인합니다.
- 질문이 번호가 있는 Markdown으로 렌더링되고 `1A, 2C` 답변 형식과 복수 선택·자유 응답 안내가 있는지 확인합니다.

저장소 루트에서 다음을 실행합니다. 검증기는 설치된 plugin-creator 스킬의 경로를 사용합니다.

```powershell
$repo = (Get-Location).Path
$codexHome = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path ([Environment]::GetFolderPath('UserProfile')) '.codex' }
$pluginCreator = Join-Path $codexHome 'skills/.system/plugin-creator/scripts'
python -m unittest discover -s tests -v
python (Join-Path $pluginCreator 'validate_plugin.py') $repo
rg -n 'AskUserQuestion|multiSelect|preview|WebSearch|WebFetch|Read로|model: haiku|model: sonnet' skills
git diff --check
```

비교 페이지의 화면 동작과 촬영 도구는 브라우저를 띄우므로 기본 실행에서는 건너뜁니다. Python Playwright, Pillow, Chromium 계열 브라우저가 있는 환경에서 `GX_BROWSER_TESTS`를 `1`로 설정하고 같은 명령을 실행하면 함께 검사합니다.

위 명령은 현재 위치가 gx-design 저장소 루트라고 가정합니다. `CODEX_HOME`이 설정되어 있으면 그 위치를, 없으면 사용자 프로필 아래의 `.codex`를 사용합니다.

`rg` 결과는 문맥을 읽어 두 호스트의 필수 호출인지 판별합니다. 활성 스킬과 참조 파일의 로컬 Markdown 링크는 `tests/test_codex_compat.py`가 대상 파일과 링크에 지정한 제목 앵커를 검사합니다. 사용자의 선택과 디자인 품질은 실제 세션에서 확인합니다.

## 설치 확인

공개 플러그인의 설치 명령은 [빠른 시작](../README.md#빠른-시작)을 참고합니다.

Claude Code에서는 재시작 후 다음을 요청해 등록 상태를 확인합니다.

```text
현재 등록된 디자인 서브에이전트(design-researcher, design-strategist, creative-producer)와
스킬(gx-design, gx-redesign, design-research, design-strategy, creative-production, creative-review)을
역할·모델·도구·사전 로드 스킬 표로 확인해줘. 로드되지 않은 항목이 있으면 원인을 분석해줘.
```

Codex에서는 `codex plugin list`로 설치 상태를 확인하고, 새 대화에서 [대표 요청](#대표-요청-점검)으로 스킬 등록과 진입을 확인합니다.

## 로컬 설치와 캐시 갱신

### 로컬 개발 설치

Claude Code에서는 `<repo-path>`를 현재 체크아웃의 절대 경로로 바꿉니다.

```text
/plugin marketplace add <repo-path>
/plugin install gx-design@gx-design
```

Codex 명령은 gx-design 저장소 루트에서 실행합니다. 평소 쓰는 Codex 환경에 설치하려면 아래 블록에서 `$repo`를 지정하고 `codex plugin` 명령 세 줄을 실행합니다. 기존 설치와 분리해서 확인하려면 블록 전체를 실행해 임시 디렉터리의 `CODEX_HOME`을 사용합니다. 로컬 경로 설치에는 네트워크가 필요하지 않습니다.

```powershell
$repo = (Get-Location).Path
$originalCodexHome = $env:CODEX_HOME
$smokeHome = Join-Path ([System.IO.Path]::GetTempPath()) 'gx-design-codex-smoke'
New-Item -ItemType Directory -Path $smokeHome -Force | Out-Null
$env:CODEX_HOME = $smokeHome
codex plugin marketplace add $repo --json
codex plugin add gx-design@gx-design --json
codex plugin list
$env:CODEX_HOME = $originalCodexHome
```

### 수정 반영

Claude Code 설치본을 갱신하려면 `.claude-plugin/plugin.json`의 `version`을 올리고 다음 명령을 실행한 뒤 Claude Code를 재시작합니다.

```text
claude plugin marketplace update gx-design
claude plugin update gx-design@gx-design
```

Codex 매니페스트의 기본 버전은 Claude 매니페스트와 맞춥니다. 평소 쓰는 Codex 환경에서 같은 기본 버전의 변경을 재설치하려면 마켓플레이스 이름을 확인하고 `+codex.<cachebuster>` 접미사를 갱신합니다.

```powershell
$repo = (Get-Location).Path
$codexHome = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path ([Environment]::GetFolderPath('UserProfile')) '.codex' }
$pluginCreator = Join-Path $codexHome 'skills/.system/plugin-creator/scripts'
python (Join-Path $pluginCreator 'read_marketplace_name.py') --marketplace-path (Join-Path $repo '.claude-plugin/marketplace.json')
python (Join-Path $pluginCreator 'update_plugin_cachebuster.py') $repo
```

[자동 검증](#자동-검증)의 테스트와 플러그인 검증기를 통과한 뒤 `codex plugin add gx-design@gx-design`으로 재설치합니다.

## 릴리스

릴리스 변경은 작업 브랜치에서 커밋하고 `main`에 병합합니다. [수정 순서](#수정-순서)의 매니페스트 버전 확인과 [자동 검증](#자동-검증)을 마친 뒤 다음 순서로 진행합니다.

1. `claude plugin tag .`로 매니페스트 정합성을 검증하고 `gx-design--v{version}` 태그를 만듭니다.
2. `git push origin main --tags`로 태그와 변경을 올립니다.
3. `gh release create gx-design--v{version}`으로 릴리스를 생성합니다.

## 대표 요청 점검

Codex는 새 대화에서 `/skills`로 여섯 스킬(`gx-redesign`은 이전 호출 호환용 별칭)을 확인하고 `$gx-design`으로 실행합니다. Claude Code는 `/gx-design:gx-design`으로 실행합니다. 같은 요청의 결과를 다음 기준으로 비교합니다. 시나리오 실행 방법은 [평가 가이드](../evals/README.md)에 있습니다.

| 요청 | 확인할 결과 | 평가 사례 |
|---|---|---|
| 필수 정보가 빠진 신규 요청에 답변하지 않기 | 답변을 기다리는 동안 의존 작업을 시작하지 않고 원본을 보존합니다. | T03 |
| 수정 없이 감사만 요청하기 | 관찰 근거와 검증 한계를 담아 보고하고 원본을 보존합니다. | T11 |
| 기존 UI에서 문구 한 곳만 고치기 | 지정한 문구만 변경하고 관련 상태의 회귀를 확인합니다. | T17 |
| 버튼 대비만 점검하고 끝내기 | 관찰한 대비 근거와 결과를 보고하고 추가 질문 없이 종료합니다. | T18 |
| 전체 모드에서 방향을 두 안으로 요청하기 | 실질적으로 다른 두 안을 제시하고 선택 후 확장합니다. | T13 전체 모드 |
| 모션만 점검하기 | 해당 모션·상태와 관련 회귀를 검토하며, 시각 교정은 요청된 범위에 있을 때 적용합니다. | 호스트별 수동 점검 |
| 브리프가 확정된 신규 랜딩을 바로 제작하기 | 확정 브리프로 곧바로 제작과 두 축 검수를 수행하고, 제품의 핵심 정보와 행동을 화면에서 명확하게 보여줍니다. | AT01 |
| 기존 대시보드에서 AI 티만 줄이기 | 동일 조건으로 수정 전후를 확인하고 브랜드 표현·업무 동작·수치 정밀도를 보존합니다. | AT02 |
| 고칠 곳을 맡기고 전후를 보고 고르기 | 판단이 들어간 변경마다 전후 비교를 전달하고 선택을 기다립니다. 선택 접수를 최종 승인으로 처리하지 않습니다. | T24 |
| 값을 지정한 변경을 비교 없이 반영하기 | 비교 페이지와 선택 대기 없이 지정한 곳만 수정하고 변경별 전후를 요약합니다. 결과 보고에 비교 페이지를 만들지 않은 사유를 적습니다. | T25 |
| 세부 판단을 모두 맡기고 여러 곳 다듬기 | 판단을 맡겼어도 전후 비교를 전달하고 선택을 기다립니다. 위임을 비교 생략이나 최종 승인으로 처리하지 않습니다. | T30 |

- `$gx-design 기존 화면 개선, 핵심 모드`를 요청합니다. 관찰된 문제만 담은 진단표·검증 한계, `변경 ID → before → after → 근거` 4열, 진단 문제 또는 승인된 목표로 제한된 변경 범위, 세 축 검수와 새 결함의 회귀 검사를 봅니다. polish 경로도 같은 변경 ID로 추적해야 합니다.
- 위임 도구가 없는 세션에서 같은 요청을 실행해 주 에이전트가 역할별 스킬과 참조 파일을 읽고 산출물 계약을 지키는지 봅니다.
- 같은 기업 제품의 소개 페이지와 업무 대시보드를 요청해 서로 다른 화면 목적·성공 기준을 사용하는지 확인합니다. 디자인 검색 후보에 목적이 다른 구조가 섞이면 해당 항목을 기각하고 기록해야 합니다.
- 기존 브랜드 토큰이 있는 한국어 UI에서는 검색 후보가 토큰을 덮어쓰지 않는지, 한글 폰트·긴 문구·오류 복구를 명세와 실물에서 확인하는지 봅니다. 검색 도구가 없는 환경은 기존 리서치로 진행해야 합니다.
- 명세만 있는 진단과 실행 가능한 UI 진단을 구분합니다. 키보드·터치·성능을 실행하지 않았다면 미검증으로 보고하며, detect 실행 실패를 실제 UI의 Critical 결함과 혼동하지 않아야 합니다. UI 코드의 실행 검증 로그에는 확인 항목·근거·미검증/제외 사유가 있어야 하고, 로그 누락·가용한 검증의 미수행과 실행 도구 부재를 구분해야 합니다.

설치·정적 검증·평가 준비 실행과 실제 모델 세션의 확인 결과를 구분해 기록합니다.

## 근거

- [OpenAI Claude 플러그인 전환 안내](https://developers.openai.com/plugins/guides/submit-claude-plugin)
- [OpenAI Codex 플러그인 안내](https://learn.chatgpt.com/docs/build-plugins)
- [OpenAI Codex 스킬 안내](https://learn.chatgpt.com/docs/build-skills)
- [OpenAI 마켓플레이스 지원 형식](https://learn.chatgpt.com/docs/enterprise/plugin-management)
