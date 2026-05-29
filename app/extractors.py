import html
import os
import re
import shutil
import subprocess
import zipfile
from pathlib import Path
from typing import Optional
from xml.etree import ElementTree


TEXT_EXTENSIONS = {
    ".txt",
    ".md",
    ".markdown",
    ".csv",
    ".tsv",
    ".log",
    ".json",
    ".yaml",
    ".yml",
    ".ini",
    ".conf",
}


def extract_text(path: Path) -> str:
    """Extract readable text from a local document using offline tools only."""
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix in TEXT_EXTENSIONS:
        return _read_text(path)
    if suffix in {".html", ".htm"}:
        return _strip_html(_read_text(path))
    if suffix == ".docx":
        return _extract_docx(path)
    if suffix == ".pdf":
        return _extract_pdf(path)
    return _read_text(path)


def _read_text(path: Path) -> str:
    data = path.read_bytes()
    for encoding in ("utf-8", "utf-8-sig", "gb18030", "big5", "latin-1"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="ignore")


def _strip_html(text: str) -> str:
    text = re.sub(r"(?is)<(script|style).*?>.*?</\1>", " ", text)
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    return html.unescape(_normalize_space(text))


def _extract_docx(path: Path) -> str:
    parts = []
    with zipfile.ZipFile(path) as archive:
        names = [
            "word/document.xml",
            *sorted(n for n in archive.namelist() if n.startswith("word/header")),
            *sorted(n for n in archive.namelist() if n.startswith("word/footer")),
        ]
        for name in names:
            if name not in archive.namelist():
                continue
            root = ElementTree.fromstring(archive.read(name))
            for paragraph in root.iter("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}p"):
                runs = [
                    node.text or ""
                    for node in paragraph.iter("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t")
                ]
                line = "".join(runs).strip()
                if line:
                    parts.append(line)
    return "\n".join(parts)


def _extract_pdf(path: Path) -> str:
    text = _extract_pdf_with_pdftotext(path)
    if text:
        return text
    return _extract_pdf_strings(path)


def _extract_pdf_with_pdftotext(path: Path) -> Optional[str]:
    if not shutil.which("pdftotext"):
        return None
    try:
        result = subprocess.run(
            ["pdftotext", "-layout", str(path), "-"],
            check=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    text = result.stdout.decode("utf-8", errors="ignore").strip()
    return text or None


def _extract_pdf_strings(path: Path) -> str:
    data = path.read_bytes()
    chunks = []
    for raw in re.findall(rb"\((.{4,}?)\)", data, flags=re.S):
        raw = raw.replace(rb"\\n", b"\n").replace(rb"\\r", b"\n").replace(rb"\\t", b"\t")
        try:
            chunks.append(raw.decode("utf-8"))
        except UnicodeDecodeError:
            chunks.append(raw.decode("latin-1", errors="ignore"))
    if chunks:
        return _normalize_space("\n".join(chunks))
    printable = re.findall(rb"[\x09\x0a\x0d\x20-\x7e]{6,}", data)
    return "\n".join(part.decode("latin-1", errors="ignore") for part in printable)


def safe_filename(filename: str) -> str:
    name = os.path.basename(filename or "document")
    name = re.sub(r"[^\w.\-\u4e00-\u9fff]+", "_", name, flags=re.UNICODE).strip("._")
    return name or "document"


def _normalize_space(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t\f\v]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()
