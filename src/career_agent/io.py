"""Input and output helpers for Career Copilot."""

from __future__ import annotations

import json
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree


class InputReadError(RuntimeError):
    """Raised when a user-provided input file cannot be read."""


PATHLIKE_SUFFIXES = {".txt", ".md", ".pdf", ".docx", ".json", ".yaml", ".yml"}
SENSITIVE_INPUT_NAMES = {
    ".env",
    ".env.local",
    ".env.development",
    ".env.production",
    "id_rsa",
    "id_ed25519",
}
SENSITIVE_INPUT_SUFFIXES = {".key", ".pem", ".p12", ".pfx"}
MAX_INPUT_FILE_BYTES = 5 * 1024 * 1024


def read_text_or_literal(value: str | None, default: str) -> tuple[str, str | None]:
    """Read text from a path if it exists, otherwise treat the value as literal text."""
    if not value:
        return default, "default"
    candidate = Path(value)
    if candidate.exists():
        _validate_existing_input_file(candidate)
        return candidate.read_text(encoding="utf-8"), str(candidate)
    if _looks_like_path(value):
        raise InputReadError(f"输入看起来像文件路径但不存在：{value}")
    return value, None


def read_json_or_text(value: str | None) -> object:
    """Read a JSON file, parse a JSON string, or return raw text."""
    if not value:
        return None
    candidate = Path(value)
    if candidate.exists():
        _validate_existing_input_file(candidate)
        text = candidate.read_text(encoding="utf-8")
    else:
        text = value
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return text


def extract_resume_text(path_or_text: str | None, default: str) -> tuple[str, str | None]:
    """Extract resume text from md/txt/pdf/docx or treat input as raw text."""
    if not path_or_text:
        return default, "default"
    path = Path(path_or_text)
    if not path.exists():
        if _looks_like_path(path_or_text):
            raise InputReadError(f"简历路径不存在：{path_or_text}")
        return path_or_text, None
    _validate_existing_input_file(path)
    suffix = path.suffix.lower()
    if suffix in {".md", ".txt"}:
        return path.read_text(encoding="utf-8"), str(path)
    if suffix == ".pdf":
        return _extract_pdf(path), str(path)
    if suffix == ".docx":
        return _extract_docx(path), str(path)
    raise InputReadError(
        f"Unsupported resume format '{suffix}'. Use .md, .txt, .pdf, or .docx."
    )


def redact_contact_info(text: str) -> str:
    """Redact basic contact information before sending resume text to an LLM."""
    redacted = re.sub(
        r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b",
        "[REDACTED_EMAIL]",
        text,
        flags=re.IGNORECASE,
    )
    redacted = re.sub(
        r"(?<!\d)(?:\+?86[-\s]?)?1[3-9]\d[-\s]?\d{4}[-\s]?\d{4}(?!\d)",
        "[REDACTED_PHONE]",
        redacted,
    )
    return redacted


def _looks_like_path(value: str) -> bool:
    rendered = value.strip()
    if not rendered:
        return False
    if "/" in rendered or "\\" in rendered or rendered.startswith("~"):
        return True
    return Path(rendered).suffix.lower() in PATHLIKE_SUFFIXES


def _validate_existing_input_file(path: Path) -> None:
    if path.is_symlink():
        raise InputReadError(f"Refusing to read symlink input file: {path}")
    name = path.name.lower()
    suffix = path.suffix.lower()
    if name in SENSITIVE_INPUT_NAMES or suffix in SENSITIVE_INPUT_SUFFIXES:
        raise InputReadError(f"Refusing to read sensitive input file: {path.name}")
    try:
        size = path.stat().st_size
    except OSError as exc:
        raise InputReadError(f"Could not stat input file {path}: {exc}") from exc
    if size > MAX_INPUT_FILE_BYTES:
        raise InputReadError(
            f"Input file {path} is too large ({size} bytes); limit is {MAX_INPUT_FILE_BYTES} bytes."
        )


def _extract_pdf(path: Path) -> str:
    try:
        from pypdf import PdfReader  # type: ignore

        reader = PdfReader(str(path))
        text = "\n".join(page.extract_text() or "" for page in reader.pages).strip()
        if text:
            return text
    except Exception:
        pass

    # Fallback for simple text streams; useful for clear errors and smoke tests.
    raw = path.read_bytes().decode("latin-1", errors="ignore")
    matches = re.findall(r"\(([^()]*)\)\s*Tj", raw)
    if not matches:
        matches = re.findall(r"\(([^()]*)\)", raw)
    text = "\n".join(_unescape_pdf_text(item) for item in matches).strip()
    if not text:
        raise InputReadError(
            f"Could not extract text from {path}. Try exporting the resume as Markdown or TXT."
        )
    return text


def _unescape_pdf_text(text: str) -> str:
    return (
        text.replace(r"\(", "(")
        .replace(r"\)", ")")
        .replace(r"\\", "\\")
        .replace(r"\n", "\n")
    )


def _extract_docx(path: Path) -> str:
    try:
        from docx import Document  # type: ignore

        doc = Document(str(path))
        text = "\n".join(p.text for p in doc.paragraphs if p.text).strip()
        if text:
            return text
    except Exception:
        pass

    try:
        with zipfile.ZipFile(path) as archive:
            document = archive.read("word/document.xml")
    except Exception as exc:
        raise InputReadError(
            f"Could not read DOCX file {path}. Try exporting the resume as Markdown or TXT."
        ) from exc

    root = ElementTree.fromstring(document)
    namespace = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    chunks = [node.text or "" for node in root.iter(f"{namespace}t")]
    text = "\n".join(chunk for chunk in chunks if chunk).strip()
    if not text:
        raise InputReadError(
            f"Could not extract text from {path}. Try exporting the resume as Markdown or TXT."
        )
    return text


def write_text(path: Path, content: str) -> None:
    """Write UTF-8 text, creating parent directories."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def write_json(path: Path, content: object) -> None:
    """Write formatted JSON, creating parent directories."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(content, ensure_ascii=False, indent=2), encoding="utf-8")
