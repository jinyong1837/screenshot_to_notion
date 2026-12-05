"""Notion 데이터베이스 하위 페이지 생성, 문단 분할 및 이미지 업로드 모듈."""

from datetime import datetime
import mimetypes
import os
import requests
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from config import get_notion_headers

MAX_BLOCK_CHARS = 1900


def split_text_chunks(text: str, max_len: int = MAX_BLOCK_CHARS) -> list[str]:
    """긴 본문을 노션 rich_text 제한에 맞게 문단 우선으로 분할합니다."""
    text = (text or "").strip()
    if not text:
        return ["(분석 내용 없음)"]

    chunks = []
    current = ""

    for paragraph in text.split("\n\n"):
        candidate = f"{current}\n\n{paragraph}" if current else paragraph
        if len(candidate) <= max_len:
            current = candidate
            continue

        if current:
            chunks.append(current)
            current = ""

        # 단일 문단이 max_len을 초과하는 경우 줄 단위 / 강제 슬라이싱
        if len(paragraph) <= max_len:
            current = paragraph
        else:
            for line in paragraph.splitlines():
                line_candidate = f"{current}\n{line}" if current else line
                if len(line_candidate) <= max_len:
                    current = line_candidate
                else:
                    if current:
                        chunks.append(current)
                        current = ""
                    while len(line) > max_len:
                        chunks.append(line[:max_len])
                        line = line[max_len:]
                    current = line

    if current:
        chunks.append(current)

    return chunks


def _fetch_db_schema_names(database_id: str) -> dict:
    """DB 스키마를 조회해 title/category/tags/date 실제 속성명을 탐지합니다."""
    defaults = {
        "title": "Name",
        "category": "Category",
        "tags": "Tags",
        "date": "Date",
        "available": None,
    }
    try:
        res = requests.get(
            f"https://api.notion.com/v1/databases/{database_id}",
            headers=get_notion_headers(include_json=True),
            timeout=10,
        )
        res.raise_for_status()
        props = res.json().get("properties", {})
        defaults["available"] = set(props.keys())

        for prop_name, prop_meta in props.items():
            if prop_meta.get("type") == "title":
                defaults["title"] = prop_name
                break

        for candidate in ("Category", "카테고리", "분야"):
            if candidate in props:
                defaults["category"] = candidate
                break

        for candidate in ("Tags", "태그", "프로젝트"):
            if candidate in props:
                defaults["tags"] = candidate
                break

        for candidate in ("Date", "날짜", "작성일"):
            if candidate in props:
                defaults["date"] = candidate
                break
    except requests.exceptions.RequestException:
        pass

    return defaults


def _build_body_blocks(body_text: str) -> list[dict]:
    """분할된 본문 청크를 노션 블록 리스트로 변환합니다."""
    chunks = split_text_chunks(body_text, MAX_BLOCK_CHARS)
    blocks = []
    for idx, chunk in enumerate(chunks):
        if idx == 0:
            blocks.append(
                {
                    "object": "block",
                    "type": "callout",
                    "callout": {
                        "icon": {"emoji": "🤖"},
                        "rich_text": [
                            {"type": "text", "text": {"content": chunk}}
                        ],
                    },
                }
            )
        else:
            blocks.append(
                {
                    "object": "block",
                    "type": "paragraph",
                    "paragraph": {
                        "rich_text": [
                            {"type": "text", "text": {"content": chunk}}
                        ]
                    },
                }
            )
    return blocks


@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=2, max=10),
    retry=retry_if_exception_type(requests.exceptions.RequestException),
    reraise=True,
)
def create_db_page(
    database_id: str,
    title: str,
    category: str,
    tags: list[str] | None,
    body_text: str,
) -> str:
    """노션 데이터베이스에 하위 페이지를 생성하고 새 page_id를 반환합니다."""
    schema = _fetch_db_schema_names(database_id)
    available = schema["available"]

    properties = {
        schema["title"]: {
            "title": [{"type": "text", "text": {"content": title[:200]}}]
        }
    }

    if category and (available is None or schema["category"] in available):
        properties[schema["category"]] = {"select": {"name": category}}

    if tags and (available is None or schema["tags"] in available):
        properties[schema["tags"]] = {
            "multi_select": [{"name": tag} for tag in tags]
        }

    if available is None or schema["date"] in available:
        properties[schema["date"]] = {
            "date": {"start": datetime.now().strftime("%Y-%m-%d")}
        }

    blocks = _build_body_blocks(body_text)

    # Notion POST /v1/pages는 한 번에 최대 100개 children 허용
    payload = {
        "parent": {"database_id": database_id},
        "properties": properties,
        "children": blocks[:100],
    }

    res = requests.post(
        "https://api.notion.com/v1/pages",
        headers=get_notion_headers(include_json=True),
        json=payload,
        timeout=20,
    )
    res.raise_for_status()
    new_page_id = res.json()["id"]

    # 본문이 100블록을 초과할 경우 나머지 블록 추가
    for start in range(100, len(blocks), 100):
        extra_res = requests.patch(
            f"https://api.notion.com/v1/blocks/{new_page_id}/children",
            headers=get_notion_headers(include_json=True),
            json={"children": blocks[start : start + 100]},
            timeout=20,
        )
        extra_res.raise_for_status()

    return new_page_id


@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=2, max=10),
    retry=retry_if_exception_type(requests.exceptions.RequestException),
    reraise=True,
)
def upload_and_display_image(page_id: str, file_path: str) -> bool:
    """기존 Auto_Notion.py와 동일한 3단계 방식으로 이미지를 업로드하고 페이지에 첨부합니다."""
    file_name = os.path.basename(file_path)
    file_size_mb = os.path.getsize(file_path) / (1024 * 1024)
    mime_type, _ = mimetypes.guess_type(file_path)
    content_type = mime_type or "image/png"

    headers_json = get_notion_headers(include_json=True)
    headers_upload = get_notion_headers(include_json=False)

    # Step 1: 업로드 객체 생성
    create_res = requests.post(
        "https://api.notion.com/v1/file_uploads",
        headers=headers_json,
        json={"filename": file_name, "content_type": content_type},
        timeout=20,
    )
    create_res.raise_for_status()

    upload_info = create_res.json()
    file_upload_id = upload_info["id"]
    upload_url = (
        upload_info.get("upload_url")
        or f"https://api.notion.com/v1/file_uploads/{file_upload_id}/send"
    )

    # Step 2: 바이너리 업로드
    with open(file_path, "rb") as f:
        files = {"file": (file_name, f, content_type)}
        send_res = requests.post(
            upload_url, headers=headers_upload, files=files, timeout=30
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
    res_append = requests.patch(
        append_url, headers=headers_json, json=payload, timeout=20
    )
    res_append.raise_for_status()

    return True
