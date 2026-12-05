"""파이프라인 전역 설정 및 환경 변수 로드 모듈."""

import os
from dotenv import load_dotenv

load_dotenv()

# API 및 모델 설정
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")

NOTION_API_KEY = os.getenv("NOTION_API_KEY")
NOTION_VERSION = "2022-06-28"

# 노션 데이터베이스 ID
NOTION_DB_FORENSIC = os.getenv("NOTION_DB_FORENSIC")
NOTION_DB_CODE = os.getenv("NOTION_DB_CODE")

# 로컬 스크린샷 루트 경로
SCREENSHOT_DIR = r"C:\Users\kkjjy\OneDrive\사진\Screenshots"

# 타겟별 폴더, DB ID 및 기본 카테고리 매핑
TARGET_CONFIG = {
    "forensic": {
        "folder": "forensic",
        "db_id": NOTION_DB_FORENSIC,
        "default_category": "Forensic",
    },
    "code_review": {
        "folder": "code_review",
        "db_id": NOTION_DB_CODE,
        "default_category": "Code Review",
    },
    "architec": {
        "folder": "architec",
        "db_id": NOTION_DB_CODE,
        "default_category": "Architecture",
    },
}


def get_notion_headers(include_json: bool = True) -> dict:
    """Notion API 호출용 공통 헤더를 반환합니다."""
    headers = {
        "Authorization": f"Bearer {NOTION_API_KEY}",
        "Notion-Version": NOTION_VERSION,
    }
    if include_json:
        headers["Content-Type"] = "application/json"
    return headers
