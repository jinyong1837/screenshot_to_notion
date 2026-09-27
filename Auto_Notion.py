import argparse
import glob
import os
from datetime import datetime
from dotenv import load_dotenv
from google import genai
from PIL import Image
from google.genai import types
import requests
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

# 1. 환경 변수 로드
load_dotenv()

NOTION_API_KEY = os.getenv("NOTION_API_KEY")
client = genai.Client(api_key=os.getenv("GEMINI_API_KEY")) 
PAGE_MAP = {
    "forensic": os.getenv("NOTION_PAGE_FORENSIC"),
    "code": os.getenv("NOTION_PAGE_CODE"),
}

SCREENSHOT_DIR = r"C:\Users\kkjjy\OneDrive\사진\Screenshots"
NOTION_VERSION = "2022-06-28"

HEADERS_JSON = {
    "Authorization": f"Bearer {NOTION_API_KEY}",
    "Notion-Version": NOTION_VERSION,
    "Content-Type": "application/json",
}


def get_target_files_multi(pattern_list):
    """여러 개의 패턴 리스트를 받아 중복 없이 시간순 정렬된 파일 목록 반환"""
    all_files = set()  # 중복 수집 방지용 집합

    for pattern in pattern_list:
        search_path = os.path.join(SCREENSHOT_DIR, f"*{pattern}*.png")
        found = glob.glob(search_path)
        all_files.update(found)

    # 리스트 변환 후 생성 시간순으로 정렬
    file_list = sorted(list(all_files), key=os.path.getmtime)
    return file_list


def generate_gemini_analysis(file_paths: list, target_type: str) -> str:
    """수집된 이미지 경로 리스트를 받아 Gemini 모델로 마크다운 분석 보고서를 생성합니다."""
    print(f"🤖 [Gemini] 총 {len(file_paths)}장의 스크린샷 분석 중...")

    contents = []

    # 1. 이미지 바이너리/객체 안전하게 추가 (중복 루프 제거)
    for path in file_paths:
        contents.append(Image.open(path))

    # 2. 타겟(forensic / code)별 프롬프트 분기 설정
    if target_type == "forensic":
        prompt = f"""
        너는 디지털 포렌식 전문 분석가입니다.
        제시된 {len(file_paths)}장의 스크린샷 증거 사진을 타임라인순으로 분석해.
        
        다음 구조의 마크다운(Markdown) 텍스트로 답해:
        ### 🔍 디지털 포렌식 스크린샷 수집 분석 보고서
        - **수집 파일 수**: {len(file_paths)}개
        - **증거 타임라인 및 핵심 행위**: (각 이미지별 주요 화면 및 텍스트 요약)
        - **포렌식 특이사항 메모**: (이상 징후 또는 추후 확인 필요 사항)
        """
    else:  # 'code' target
        prompt = f"""
        너는 컴퓨터공학 교수야.
        제시된 {len(file_paths)}장의 스크린샷을 분석해서 컴퓨터공학을 전공한 사람이라면 알아야하는 기초적인 개념, 해당 스크린샷의 핵심을 짚어줘.
        
        다음 구조의 마크다운(Markdown) 텍스트로 답해:
        ### 💡 코드 구현 및 디버깅 기록
        - **참고/질문 스크린샷 수**: {len(file_paths)}개
        - **핵심 코드 및 에러 요약**: (화면에 보이는 에러 메시지나 코드 핵심 정리)
        - **해결 방안 및 팁**: (추후 참고할 가이드)
        """

    # 이미지 뒤에 프롬프트 추가
    contents.append(prompt)

    # 3. Gemini 모델 호출 (단일 키워드 인자 규격 적용)
    response = client.models.generate_content(
        model="gemini-3.6-flash", contents=contents
    )

    return response.text


@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=2, max=10),
    retry=retry_if_exception_type(requests.exceptions.RequestException),
    reraise=True,
)
def upload_and_display_image(page_id, file_path):
    file_name = os.path.basename(file_path)
    file_size_mb = os.path.getsize(file_path) / (1024 * 1024)

    # Step 1: 업로드 객체 생성
    create_res = requests.post(
        "https://api.notion.com/v1/file_uploads",
        headers=HEADERS_JSON,
        json={"filename": file_name, "content_type": "image/png"},
    )
    create_res.raise_for_status()  # 에러 발생 시 Exception을 발생시켜 재시도 유도

    upload_info = create_res.json()
    file_upload_id = upload_info["id"]
    upload_url = (
        upload_info.get("upload_url")
        or f"https://api.notion.com/v1/file_uploads/{file_upload_id}/send"
    )

    # Step 2: 바이너리 업로드
    headers_upload = {
        "Authorization": f"Bearer {NOTION_API_KEY}",
        "Notion-Version": NOTION_VERSION,
    }
    with open(file_path, "rb") as f:
        files = {"file": (file_name, f, "image/png")}
        send_res = requests.post(
            upload_url, headers=headers_upload, files=files
        )
    send_res.raise_for_status()

    # Step 3: image 블록 렌더링
    append_url = f"https://api.notion.com/v1/blocks/{page_id}/children"
    payload = {
        "children": [
            {
                "object": "block",
                "type": "heading_2",
                "heading_2": {
                    "rich_text": [
                        {
                            "type": "text",
                            "text": {
                                "content": f"📸 스크린샷 ({datetime.now().strftime('%Y-%m-%d %H:%M:%S')})"
                            },
                        }
                    ]
                },
            },
            {
                "object": "block",
                "type": "image",
                "image": {
                    "type": "file_upload",
                    "file_upload": {"id": file_upload_id},
                    "caption": [
                        {
                            "type": "text",
                            "text": {
                                "content": f"파일명: {file_name} ({file_size_mb:.2f}MB)"
                            },
                        }
                    ],
                },
            },
        ]
    }
    res_append = requests.patch(append_url, headers=HEADERS_JSON, json=payload)
    res_append.raise_for_status()

    return True


@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=2, max=10),
    retry=retry_if_exception_type(requests.exceptions.RequestException),
    reraise=True,
)
def upload_analysis_text(page_id, analysis_text):
    """Gemini가 분석한 마크다운 요약글을 노션 상단 콜아웃 블록으로 올립니다."""
    append_url = f"https://api.notion.com/v1/blocks/{page_id}/children"
    payload = {
        "children": [
            {
                "object": "block",
                "type": "callout",
                "callout": {
                    "icon": {"emoji": "🤖"},
                    "rich_text": [
                        {"type": "text", 
                         "text": {"content": analysis_text[:2000]},
                        }
                    ],
                },
            }
        ]
    }
    res_append = requests.patch(append_url, headers=HEADERS_JSON, json=payload)
    res_append.raise_for_status()


def main():
    parser = argparse.ArgumentParser(
        description="노션 스크린샷 자동 업로드 파이프라인"
    )
    # 1. 타겟 페이지 지정 (필수)
    parser.add_argument(
        "target",
        choices=["forensic", "code"],
        help="업로드할 타겟 페이지 선택 (forensic / code)",
    )

    # 2. 검색 패턴 지정 (필수 + 기본값 제거 + 다중 패턴 허용)
    parser.add_argument(
        "--pattern",
        "-p",
        nargs="+",  # 여러 개 시간대 패턴을 한 번에 전달 가능
        required=True,  # ⚠️ 필수 입력! 실수로 안 적으면 실행 안 됨
        help="검색할 스크린샷 시간대 패턴 (예: '2026-08-29 1518' '2026-08-29 1519')",
    )

    args = parser.parse_args()
    target_page_id = PAGE_MAP.get(args.target)

    if not target_page_id:
        print(
            f"❌ .env 파일에 NOTION_PAGE_{args.target.upper()} 설정이 없습니다."
        )
        return

    print(f"🎯 [타겟] {args.target.upper()} 페이지 | [패턴] '{args.pattern}'")
    files = get_target_files_multi(args.pattern)

    if not files:
        print(f"❌ 검색 패턴 '{args.pattern}'에 일치하는 스크린샷이 없습니다.")
        return

    print(f"📂 총 {len(files)}개의 대상 파일을 발견했습니다.")

    # 1. Gemini 멀티모달 종합 분석
    try:
        analysis_report = generate_gemini_analysis(files, args.target)
        upload_analysis_text(target_page_id, analysis_report)
        print("  └ 🤖 Gemini 분석 보고서 업로드 완료!")
    except Exception as e:
        print(f"  └ ❌ Gemini 분석 처리 실패: {e}")

    # 2. 개별 스크린샷 이미지 업로드
    for file_path in files:
        print(f"🚀 전송 중: {os.path.basename(file_path)}")
        try:
            if upload_and_display_image(target_page_id, file_path):
                print("  └ 🎉 업로드 성공!")
        except Exception as e:
            print(f"  └ ❌ 3회 시도 후 최종 실패: {e}")


if __name__ == "__main__":
    main()