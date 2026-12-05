"""신규 노션 스크린샷 분석 및 데이터베이스 업로드 CLI 엔트리포인트."""

import argparse
from datetime import datetime
import os
import time

from config import GEMINI_MODEL, TARGET_CONFIG
from file_manager import archive_files, scan_target_files
from gemini_analyzer import analyze_images
from notion_client import create_db_page, upload_and_display_image


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="노션 DB 기반 스크린샷 분석 및 자동 업로드 파이프라인 (v2)"
    )
    parser.add_argument(
        "target",
        choices=list(TARGET_CONFIG.keys()),
        help="업로드할 타겟 폴더 및 DB 선택 (forensic / code_review / architec)",
    )
    parser.add_argument(
        "--pattern",
        "-p",
        nargs="+",
        default=None,
        help="파일명 필터링 패턴 (미지정 시 대상 폴더 전체 이미지 스캔)",
    )
    parser.add_argument(
        "--prompt",
        default=None,
        help="기본 내장 프롬프트를 완전히 덮어쓸 사용자 정의 프롬프트",
    )
    parser.add_argument(
        "--prompt-file",
        default=None,
        help="기본 프롬프트를 덮어쓸 텍스트 파일 경로 (UTF-8)",
    )
    parser.add_argument(
        "--title",
        default=None,
        help="노션 DB 페이지 제목 직접 지정 (미지정 시 Gemini가 자동 생성)",
    )
    parser.add_argument(
        "--category",
        default=None,
        help="노션 DB 카테고리 오버라이드 (예: Troubleshooting)",
    )
    parser.add_argument(
        "--tags",
        nargs="+",
        default=None,
        help="노션 DB 태그 목록 (예: --tags AGY Windows-CLI PowerShell)",
    )
    parser.add_argument(
        "--model",
        default=None,
        help=f"사용할 Gemini 모델 오버라이드 (기본값: {GEMINI_MODEL})",
    )
    parser.add_argument(
        "--archive",
        action="store_true",
        help="업로드 완료된 스크린샷을 archive/YYYY-MM-DD/ 폴더로 이동",
    )
    return parser


def main():
    start_time = time.perf_counter()
    parser = build_parser()
    args = parser.parse_args()

    target_info = TARGET_CONFIG[args.target]
    target_folder = target_info["folder"]
    target_db_id = target_info["db_id"]
    category = args.category or target_info["default_category"]

    if not target_db_id:
        print(
            f"❌ .env 파일에 '{args.target}' 타겟에 해당하는 노션 DB ID 설정이 없습니다."
        )
        return

    print(
        f"🎯 [타겟] {args.target} (카테고리: {category}) | [패턴] {args.pattern or '전체'}"
    )

    try:
        files = scan_target_files(target_folder, patterns=args.pattern)
    except FileNotFoundError as e:
        print(f"❌ {e}")
        return

    if not files:
        print("❌ 조건에 일치하는 스크린샷이 없습니다.")
        return

    print(f"📂 총 {len(files)}개의 대상 파일을 발견했습니다.")

    fallback_title = (
        f"[{category}] 스크린샷 분석 ({datetime.now().strftime('%Y-%m-%d %H:%M')})"
    )

    # 1. Gemini 멀티모달 분석
    try:
        analysis = analyze_images(
            file_paths=files,
            target=args.target,
            model_name=args.model,
            custom_prompt=args.prompt,
            prompt_file=args.prompt_file,
            fallback_title=fallback_title,
        )
    except Exception as e:
        print(f"❌ Gemini 분석 처리 실패: {e}")
        return

    page_title = args.title or analysis["title"]
    body_text = analysis["body"]

    # 2. Notion DB 하위 페이지 생성
    try:
        page_id = create_db_page(
            database_id=target_db_id,
            title=page_title,
            category=category,
            tags=args.tags,
            body_text=body_text,
        )
        print(f"📝 노션 DB 페이지 생성 완료: '{page_title}' (ID: {page_id})")
    except Exception as e:
        print(f"❌ 노션 DB 페이지 생성 실패: {e}")
        return

    # 3. 개별 스크린샷 이미지 업로드
    uploaded_files = []
    for file_path in files:
        print(f"🚀 전송 중: {os.path.basename(file_path)}")
        try:
            if upload_and_display_image(page_id, file_path):
                print("  └ 🎉 업로드 성공!")
                uploaded_files.append(file_path)
        except Exception as e:
            print(f"  └ ❌ 3회 시도 후 최종 실패: {e}")

    # 4. 선택적 아카이빙
    if args.archive and uploaded_files:
        moved = archive_files(uploaded_files, target_folder)
        print(f"📦 {len(moved)}개 파일을 archive 폴더로 이동했습니다.")

    elapsed = time.perf_counter() - start_time
    print(f"⏱️ 총 실행 시간: {elapsed:.2f}초")


if __name__ == "__main__":
    main()
