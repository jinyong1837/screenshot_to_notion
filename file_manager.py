"""스크린샷 하위 폴더 스캔, 패턴 필터링 및 아카이빙 모듈."""

from datetime import datetime
import fnmatch
import os
import shutil

from config import SCREENSHOT_DIR

IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".webp")


def _is_image_file(filename: str) -> bool:
    return filename.lower().endswith(IMAGE_EXTENSIONS)


def scan_target_files( 
    target_folder: str, patterns: list[str] | None = None
) -> list[str]:
    """대상 하위 폴더에서 archive를 제외한 이미지 목록을 시간순으로 반환합니다."""
    target_dir = os.path.join(SCREENSHOT_DIR, target_folder)
    if not os.path.isdir(target_dir):
        raise FileNotFoundError(
            f"대상 스크린샷 폴더를 찾을 수 없습니다: {target_dir}"
        )

    matched_files = set()

    for root, dirs, files in os.walk(target_dir):
        # archive 하위 폴더는 스캔 대상에서 제외
        dirs[:] = [d for d in dirs if d.lower() != "archive"]

        for filename in files:
            if not _is_image_file(filename):
                continue

            if patterns:
                if any(
                    fnmatch.fnmatch(filename.lower(), f"*{pat.lower()}*")
                    for pat in patterns
                ):
                    matched_files.add(os.path.join(root, filename))
            else:
                matched_files.add(os.path.join(root, filename))

    return sorted(matched_files, key=os.path.getmtime)


def archive_files(file_paths: list[str], target_folder: str) -> list[str]:
    """업로드 완료된 파일들을 target_folder/archive/YYYY-MM-DD/ 로 이동합니다."""
    date_folder = datetime.now().strftime("%Y-%m-%d")
    archive_dir = os.path.join(
        SCREENSHOT_DIR, target_folder, "archive", date_folder
    )
    os.makedirs(archive_dir, exist_ok=True)

    moved_paths = []
    for src_path in file_paths:
        if not os.path.exists(src_path):
            continue

        filename = os.path.basename(src_path)
        dst_path = os.path.join(archive_dir, filename)

        # 동일 이름 파일이 이미 존재할 경우 타임스탬프 접미사 부여
        if os.path.exists(dst_path):
            stem, ext = os.path.splitext(filename)
            suffix = datetime.now().strftime("%H%M%S")
            dst_path = os.path.join(archive_dir, f"{stem}_{suffix}{ext}")

        shutil.move(src_path, dst_path)
        moved_paths.append(dst_path)

    return moved_paths
