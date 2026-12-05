"""Gemini 멀티모달 이미지 분석 및 프롬프트 관리 모듈."""

from google import genai
from PIL import Image

from config import GEMINI_API_KEY, GEMINI_MODEL

TITLE_INSTRUCTION = (
    "응답의 가장 첫 번째 줄은 반드시 `TITLE: <전체 내용을 한눈에 파악할 수 있는 간결한 제목>` "
    "형식으로 작성하고, 한 줄 띄운 뒤 본문을 작성하세요."
)

DEFAULT_PROMPTS = {
    "forensic": """
너는 디지털 포렌식 전문 분석가입니다.
제시된 {count}장의 스크린샷 증거 사진을 타임라인순으로 분석하세요.

다음 구조의 마크다운(Markdown) 텍스트로 답하세요:
### 🔍 디지털 포렌식 스크린샷 분석 보고서
- **수집 파일 수**: {count}개
- **증거 타임라인 및 핵심 행위**: (각 이미지별 주요 화면, 아티팩트 및 텍스트 요약)
- **포렌식 특이사항 메모**: (이상 징후, 무결성/연관성 및 추후 확인 필요 사항)
""",
    "code_review": """
너는 시니어 소프트웨어 엔지니어입니다.
제시된 {count}장의 코드/터미널 스크린샷을 분석하여 포트폴리오 및 기술 블로그 기록용으로 정리하세요.

다음 구조의 마크다운(Markdown) 텍스트로 답하세요:
### 💡 코드 리뷰 및 트러블슈팅 기록
- **핵심 상황 / 문제 요약**: (화면에 보이는 코드, 에러 메시지 또는 이슈 요약)
- **원인 및 동작 원리**: (CS 기초 개념 및 근본 원인 분석)
- **해결 방안 및 개선 팁**: (적용한 해결책과 재발 방지 가이드)
""",
    "architec": """
너는 소프트웨어 아키텍트 전문 분석가입니다.
제시된 {count}장의 시스템 구조/설계 스크린샷을 분석하여 아키텍처 문서로 정리하세요.

다음 구조의 마크다운(Markdown) 텍스트로 답하세요:
### 🏗️ 아키텍처 및 설계 분석
- **시스템 구성 요약**: (주요 컴포넌트, 모듈 및 데이터 흐름)
- **설계 의도 및 트레이드오프**: (구조 선택의 이유와 장단점)
- **확장성 및 개선 포인트**: (향후 리팩토링 또는 최적화 제안)
""",
}


def resolve_prompt(
    target: str,
    file_count: int,
    custom_prompt: str | None = None,
    prompt_file: str | None = None,
) -> str:
    """CLI 옵션(--prompt / --prompt-file) 우선순위에 따라 최종 프롬프트를 생성합니다."""
    if prompt_file:
        with open(prompt_file, "r", encoding="utf-8") as f:
            base_prompt = f.read().strip()
    elif custom_prompt:
        base_prompt = custom_prompt.strip()
    else:
        template = DEFAULT_PROMPTS.get(target, DEFAULT_PROMPTS["code_review"])
        base_prompt = template.format(count=file_count).strip()

    return f"{TITLE_INSTRUCTION}\n\n{base_prompt}"


def parse_title_and_body(raw_text: str, fallback_title: str) -> dict:
    """모델 응답 첫 줄의 'TITLE: ...'을 분리해 {'title': ..., 'body': ...}를 반환합니다."""
    text = (raw_text or "").strip()
    if not text:
        return {"title": fallback_title, "body": ""}

    lines = text.splitlines()
    for idx, line in enumerate(lines):
        cleaned = line.strip().strip("*`# ")
        if not cleaned:
            continue
        if cleaned.upper().startswith("TITLE:"):
            extracted_title = cleaned[6:].strip()
            body = "\n".join(lines[idx + 1 :]).strip()
            return {
                "title": extracted_title or fallback_title,
                "body": body,
            }
        # 첫 비공백 줄이 TITLE: 형식이 아니면 전체를 본문으로 취급
        break

    return {"title": fallback_title, "body": text}


def analyze_images(
    file_paths: list[str],
    target: str,
    model_name: str | None = None,
    custom_prompt: str | None = None,
    prompt_file: str | None = None,
    fallback_title: str = "자동 생성 분석 보고서",
) -> dict:
    """이미지 목록을 Gemini로 분석해 {'title': ..., 'body': ...} 딕셔너리를 반환합니다."""
    selected_model = model_name or GEMINI_MODEL
    prompt = resolve_prompt(
        target=target,
        file_count=len(file_paths),
        custom_prompt=custom_prompt,
        prompt_file=prompt_file,
    )

    print(
        f"🤖 [Gemini: {selected_model}] 총 {len(file_paths)}장의 스크린샷 분석 중..."
    )

    client = genai.Client(api_key=GEMINI_API_KEY)
    opened_images = []
    try:
        for path in file_paths:
            img = Image.open(path)
            opened_images.append(img)

        contents = [*opened_images, prompt]
        response = client.models.generate_content(
            model=selected_model, contents=contents
        )
    finally:
        for img in opened_images:
            img.close()

    return parse_title_and_body(response.text, fallback_title=fallback_title)
