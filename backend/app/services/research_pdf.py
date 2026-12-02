"""Bounded text extraction. The web process invokes this module in a child."""
import json
import re
import subprocess
import sys
import unicodedata
from pathlib import Path

from pypdf import PdfReader


class PdfFailure(Exception):
    pass


def clean_label(value: str) -> str:
    return re.sub(r"\s+", " ", "".join(
        character for character in value
        if unicodedata.category(character) not in {"Cc", "Cf"}
    )).strip()[:240]


def normalize_text(value: str) -> str:
    value = unicodedata.normalize("NFC", value.replace("\r\n", "\n").replace("\r", "\n"))
    return "\n".join(
        re.sub(r"[ \t]+", " ", "".join(c for c in line if c == "\t" or unicodedata.category(c) != "Cc")).strip()
        for line in value.split("\n")
    ).strip()


def extract_pdf(path: Path) -> dict:
    try:
        with path.open("rb") as stream:
            reader = PdfReader(stream, strict=True)
            if reader.is_encrypted:
                raise PdfFailure("encrypted_pdf")
            if not 1 <= len(reader.pages) <= 200:
                raise PdfFailure("page_limit")
            pages = []
            characters = 0
            for page in reader.pages:
                content = normalize_text(page.extract_text() or "")
                characters += len(content)
                if characters > 240_000:
                    raise PdfFailure("text_limit")
                pages.append(content)
            if not any(pages):
                raise PdfFailure("no_extractable_text")
            info = reader.metadata
            return {
                "title": clean_label(info.title or "") if info else "",
                "author": clean_label(info.author or "") if info else "",
                "pages": pages,
            }
    except PdfFailure:
        raise
    except Exception:
        raise PdfFailure("invalid_pdf") from None


def read_pdf(path: Path) -> dict:
    try:
        process = subprocess.run(
            [sys.executable, "-m", "app.services.research_pdf", str(path)],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            timeout=18, check=True,
        )
        result = json.loads(process.stdout)
    except (subprocess.SubprocessError, ValueError, OSError):
        raise PdfFailure("extraction_failed") from None
    if "error" in result:
        raise PdfFailure(result["error"])
    return result


def chunk_pages(pages: list[str], size: int, overlap: int) -> list[tuple[int, str]]:
    chunks = []
    for page, text in enumerate(pages, start=1):
        start = 0
        while start < len(text):
            end = min(start + size, len(text))
            if end < len(text):
                boundary = max(text.rfind(" ", start + size * 3 // 4, end),
                               text.rfind("\n", start + size * 3 // 4, end))
                if boundary >= 0 and boundary - start > overlap:
                    end = boundary
            if content := text[start:end].strip():
                chunks.append((page, content))
            if end == len(text):
                break
            start = max(start + 1, end - overlap)
    return chunks


if __name__ == "__main__":
    if sys.platform == "linux":
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (512 * 1024**2, 512 * 1024**2))
        resource.setrlimit(resource.RLIMIT_CPU, (12, 15))
    try:
        print(json.dumps(extract_pdf(Path(sys.argv[1]))))
    except PdfFailure as error:
        print(json.dumps({"error": str(error)}))
