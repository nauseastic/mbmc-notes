import os
import uuid

QUEUE_LIMIT_BYTES = 4 * 1024 * 1024 * 1024  # 4GB pending queue cap
MAX_FILES_PER_SUBMISSION = 5
MAX_TOTAL_PER_SUBMISSION = 100 * 1024 * 1024  # 100MB

PER_FILE_LIMITS = {
    "image": 20 * 1024 * 1024,
    "pdf": 100 * 1024 * 1024,
    "docx": 20 * 1024 * 1024,
}

EXTENSION_MAP = {
    ".pdf": ("pdf", {"application/pdf"}),
    ".jpg": ("image", {"image/jpeg"}),
    ".jpeg": ("image", {"image/jpeg"}),
    ".png": ("image", {"image/png"}),
    ".webp": ("image", {"image/webp"}),
    ".docx": ("docx", {
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}),
}

QUEUE_FULL_MESSAGE = "Server queue full, please try again after some time"


class FileValidationError(Exception):
    def __init__(self, message, field="files"):
        super().__init__(message)
        self.message = message
        self.field = field


def _check_magic(category, ext, header: bytes):
    if category == "pdf":
        return header.startswith(b"%PDF")
    if category == "docx":
        return header.startswith(b"PK\x03\x04")
    if ext in (".jpg", ".jpeg"):
        return header.startswith(b"\xff\xd8\xff")
    if ext == ".png":
        return header.startswith(b"\x89PNG\r\n\x1a\n")
    if ext == ".webp":
        return header.startswith(b"RIFF") and len(header) >= 12 and header[8:12] == b"WEBP"
    return False


def validate_file(name: str, content_type: str, size: int, header: bytes):
    """Validate one file without touching the DB. Returns (category, mime)."""
    ext = os.path.splitext(name or "")[1].lower()
    if ext not in EXTENSION_MAP:
        raise FileValidationError(f"{name}: file type not allowed. Use pdf, jpg, png, webp, docx.")
    category, allowed_mimes = EXTENSION_MAP[ext]
    mime = (content_type or "").split(";")[0].strip().lower()
    if mime not in allowed_mimes:
        raise FileValidationError(f"{name}: MIME {mime or 'unknown'} does not match {ext}.")
    limit = PER_FILE_LIMITS[category]
    if size > limit:
        raise FileValidationError(
            f"{name}: exceeds per-file limit of {limit // (1024 * 1024)}MB.")
    if size <= 0:
        raise FileValidationError(f"{name}: empty file.")
    if not _check_magic(category, ext, header or b""):
        raise FileValidationError(f"{name}: file content does not match {ext}.")
    return category, mime


def validate_submission_files(cleaned):
    """cleaned: list of dicts with name/size. Enforces count + total caps."""
    if not cleaned:
        raise FileValidationError("At least one file is required.")
    if len(cleaned) > MAX_FILES_PER_SUBMISSION:
        raise FileValidationError(
            f"Too many files. Max {MAX_FILES_PER_SUBMISSION} per submission.")
    total = sum(f["size"] for f in cleaned)
    if total > MAX_TOTAL_PER_SUBMISSION:
        raise FileValidationError(
            f"Total size exceeds {MAX_TOTAL_PER_SUBMISSION // (1024 * 1024)}MB per submission.")
    return total


def pending_upload_to(instance, filename):
    ext = os.path.splitext(filename or "")[1].lower()
    safe = f"{uuid.uuid4().hex}{ext}"
    return f"pending/{instance.submission_id}/{safe}"


def move_file_to_published(submission_file):
    """Move one SubmissionFile from pending/ to published/. Returns new relative key."""
    import shutil

    from django.conf import settings

    old_rel = submission_file.file.name
    if not old_rel.startswith("pending/"):
        return old_rel
    new_rel = "published/" + old_rel[len("pending/"):]
    old_abs = os.path.join(settings.MEDIA_ROOT, old_rel)
    new_abs = os.path.join(settings.MEDIA_ROOT, new_rel)
    os.makedirs(os.path.dirname(new_abs), exist_ok=True)
    shutil.move(old_abs, new_abs)
    # remove now-empty pending/<submission_id>/ dir (best effort)
    try:
        os.rmdir(os.path.dirname(old_abs))
    except OSError:
        pass
    submission_file.file.name = new_rel
    submission_file.save(update_fields=["file"])
    return new_rel


def move_file_to_pending(published_rel):
    """Filesystem-only reverse move used to roll back a failed approve. No DB writes."""
    import shutil

    from django.conf import settings

    if not published_rel or not published_rel.startswith("published/"):
        return published_rel
    pending_rel = "pending/" + published_rel[len("published/"):]
    old_abs = os.path.join(settings.MEDIA_ROOT, published_rel)
    new_abs = os.path.join(settings.MEDIA_ROOT, pending_rel)
    if not os.path.exists(old_abs):
        return pending_rel
    os.makedirs(os.path.dirname(new_abs), exist_ok=True)
    shutil.move(old_abs, new_abs)
    # restore pre-move directory state (best effort)
    try:
        os.rmdir(os.path.dirname(old_abs))
    except OSError:
        pass
    try:
        os.rmdir(os.path.dirname(os.path.dirname(old_abs)))
    except OSError:
        pass
    return pending_rel
