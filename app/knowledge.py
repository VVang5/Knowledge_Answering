from __future__ import annotations

import hashlib
import json
import math
import re
import shutil
import subprocess
import zipfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable


ROOT = Path(__file__).resolve().parents[1]
DOCUMENT_DIR = ROOT / "Document_Save"
OFFICIAL_SUBDIR = "Document_official"
OTHER_SUBDIR = "Document_other"
OFFICIAL_DIR = DOCUMENT_DIR / OFFICIAL_SUBDIR
OTHER_DIR = DOCUMENT_DIR / OTHER_SUBDIR
INDEX_DIR = ROOT / "Index_Data"
TEXT_DIR = INDEX_DIR / "texts"
MANIFEST = INDEX_DIR / "manifest.json"

MAX_CHUNK_CHARS = 900
CHUNK_OVERLAP = 120
MIN_SCORE = 0.08
SUPPORTED_EXTENSIONS = {
    ".pdf",
    ".docx",
    ".doc",
    ".xlsx",
    ".pptx",
    ".txt",
    ".md",
    ".markdown",
    ".sh",
    ".service",
    ".csv",
    ".tsv",
    ".log",
    ".json",
    ".yaml",
    ".yml",
    ".ini",
    ".conf",
}
SKIP_NAMES = {".DS_Store", "Thumbs.db", "desktop.ini"}
SKIP_EXTENSIONS = {".zip", ".gz", ".tar", ".iso", ".rpm", ".jpg", ".jpeg", ".png", ".gif"}
CJK_CHAR_STOPS = set("的一是在和与及或为到从把被了中上下面后前此该其有无是否可吗呢啊")
QUERY_STOPS = {"什么", "怎么", "如何", "是否", "可以", "进行", "使用", "通过", "关于", "相关", "回答", "存在", "不存"}


@dataclass
class Chunk:
    doc_id: int
    chunk_id: int
    title: str
    path: str
    relative_path: str
    text: str
    term_counts: dict[str, int]
    norm: float = 0.0


def clean_text(value: str) -> str:
    value = value.replace("\x00", " ")
    value = re.sub(r"[ \t]+", " ", value)
    value = re.sub(r"\n{3,}", "\n\n", value)
    return value.strip()


def tokenize(text: str) -> list[str]:
    text = text.lower()
    raw = re.findall(r"[\u4e00-\u9fff]+|[a-z0-9_./+-]+", text)
    tokens: list[str] = []
    for item in raw:
        if re.fullmatch(r"[\u4e00-\u9fff]+", item):
            if len(item) > 1:
                tokens.extend(
                    token
                    for token in (item[i : i + 2] for i in range(len(item) - 1))
                    if token not in QUERY_STOPS and not any(char in CJK_CHAR_STOPS for char in token)
                )
            if len(item) > 2:
                tokens.extend(
                    token
                    for token in (item[i : i + 3] for i in range(len(item) - 2))
                    if not any(char in CJK_CHAR_STOPS for char in token)
                )
        elif len(item) > 1:
            tokens.append(item)
    return tokens


def term_counts(text: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for token in tokenize(text):
        counts[token] = counts.get(token, 0) + 1
    return counts


def split_chunks(text: str) -> list[str]:
    paragraphs = [part.strip() for part in re.split(r"\n\s*\n", text) if part.strip()]
    chunks: list[str] = []
    current = ""
    for paragraph in paragraphs:
        if len(paragraph) > MAX_CHUNK_CHARS:
            if current:
                chunks.append(current.strip())
                current = ""
            start = 0
            while start < len(paragraph):
                chunks.append(paragraph[start : start + MAX_CHUNK_CHARS].strip())
                start += MAX_CHUNK_CHARS - CHUNK_OVERLAP
            continue
        if len(current) + len(paragraph) + 2 > MAX_CHUNK_CHARS:
            chunks.append(current.strip())
            current = paragraph
        else:
            current = f"{current}\n\n{paragraph}".strip()
    if current:
        chunks.append(current.strip())
    return chunks


class KnowledgeBase:
    def __init__(self) -> None:
        self.documents: list[dict] = []
        self.chunks: list[Chunk] = []
        self.idf: dict[str, float] = {}
        ensure_dirs()
        if not MANIFEST.exists():
            self.refresh()
        else:
            self.load()

    def load(self) -> None:
        ensure_dirs()
        self.documents = load_manifest()
        self.chunks = []
        docs = [doc for doc in self.documents if doc.get("status") == "indexed" and doc.get("text_file")]
        for doc_id, doc in enumerate(docs):
            text_file = project_path(doc["text_file"])
            if not text_file.exists():
                continue
            text = text_file.read_text(encoding="utf-8", errors="ignore")
            title = Path(doc.get("relative_path") or doc.get("path") or text_file.name).name
            body = strip_text_header(text)
            for chunk_id, chunk_text in enumerate(split_chunks(body)):
                counts = term_counts(chunk_text)
                if counts:
                    self.chunks.append(
                        Chunk(
                            doc_id=doc_id,
                            chunk_id=chunk_id,
                            title=title,
                            path=doc.get("path", ""),
                            relative_path=doc.get("relative_path", title),
                            text=chunk_text,
                            term_counts=counts,
                        )
                    )
        self._build_idf()

    def refresh(self) -> dict:
        result = build_index_from_document_save()
        self.load()
        return {"message": "文档已更新，索引已重建。", **result, **self.status()}

    def status(self, scope: str = "all") -> dict:
        chunks = self._chunks_for_scope(scope)
        indexed_docs = len({chunk.doc_id for chunk in chunks})
        skipped = sum(1 for doc in self.documents if doc.get("status", "").startswith("skipped"))
        errors = sum(1 for doc in self.documents if doc.get("status") == "error")
        return {
            "documents": indexed_docs,
            "chunks": len(chunks),
            "manifest_items": len(self.documents),
            "skipped": skipped,
            "errors": errors,
            "document_dir": str(DOCUMENT_DIR),
            "official_dir": str(OFFICIAL_DIR),
            "index_dir": str(INDEX_DIR),
            "scope": normalize_scope(scope),
        }

    def ask(self, question: str, strict: bool = True, scope: str = "all") -> dict:
        scope = normalize_scope(scope)
        results = self.search(question, limit=5, strict=strict, scope=scope)
        if not results:
            return {
                "found": False,
                "answer": missing_answer(scope),
                "sources": [],
            }
        return {
            "found": True,
            "answer": self._compose_answer(question, results),
            "sources": [
                {
                    "title": chunk.title,
                    "relative_path": chunk.relative_path,
                    "path": chunk.path,
                    "score": round(score, 4),
                    "snippet": self._snippet(chunk.text, question),
                }
                for chunk, score in results
            ],
        }

    def search(self, question: str, limit: int = 5, strict: bool = True, scope: str = "all") -> list[tuple[Chunk, float]]:
        query_counts = term_counts(question)
        if not query_counts:
            return []
        query_terms = {term for term in query_counts if self._meaningful_query_term(term)}
        query_norm = math.sqrt(sum((count * self.idf.get(term, 0.0)) ** 2 for term, count in query_counts.items()))
        if query_norm == 0:
            return []

        scored: list[tuple[Chunk, float]] = []
        for chunk in self._chunks_for_scope(scope):
            dot = 0.0
            matched_terms = set()
            title_text = f"{chunk.title} {chunk.relative_path}".lower()
            for term, q_count in query_counts.items():
                if term in chunk.term_counts:
                    if term in query_terms:
                        matched_terms.add(term)
                    dot += q_count * chunk.term_counts[term] * (self.idf.get(term, 0.0) ** 2)
                if term in query_terms and term.lower() in title_text:
                    matched_terms.add(term)
            if dot <= 0 or chunk.norm == 0:
                continue
            intent_bonus = self._intent_bonus(question, chunk.text)
            score = dot / (query_norm * chunk.norm)
            score += 0.04 * sum(1 for term in query_terms if term.lower() in title_text)
            score += intent_bonus
            coverage = len(matched_terms) / max(len(query_terms), 1)
            required_coverage = self._min_coverage(len(query_terms), strict)
            if intent_bonus >= 0.3:
                required_coverage = min(required_coverage, 0.1)
            if score >= MIN_SCORE and coverage >= required_coverage:
                scored.append((chunk, score))
        scored.sort(key=lambda item: item[1], reverse=True)
        return scored[:limit]

    def add_files(self, files: Iterable[tuple[str, bytes]], destination: str = "other") -> dict:
        ensure_dirs()
        target_dir, target_label = upload_destination(destination)
        target_dir.mkdir(parents=True, exist_ok=True)
        saved = []
        for filename, data in files:
            safe_name = safe_filename(filename)
            target = unique_path(target_dir / safe_name)
            target.write_bytes(data)
            saved.append(normalize_path(target.relative_to(DOCUMENT_DIR)))
        result = self.refresh()
        return {
            **result,
            "saved": saved,
            "destination": destination,
            "message": f"已保存 {len(saved)} 个文件到 Document_Save/{target_label}，并已更新索引。",
        }

    def _build_idf(self) -> None:
        doc_freq: dict[str, int] = {}
        for chunk in self.chunks:
            for term in chunk.term_counts:
                doc_freq[term] = doc_freq.get(term, 0) + 1
        total = max(len(self.chunks), 1)
        self.idf = {term: math.log((1 + total) / (1 + freq)) + 1.0 for term, freq in doc_freq.items()}
        for chunk in self.chunks:
            chunk.norm = math.sqrt(sum((count * self.idf.get(term, 0.0)) ** 2 for term, count in chunk.term_counts.items()))

    def _compose_answer(self, question: str, results: list[tuple[Chunk, float]]) -> str:
        lines = []
        for chunk, _ in results[:3]:
            snippet = self._snippet(chunk.text, question, max_len=520)
            page = self._page_label(snippet) or self._page_label(chunk.text)
            page_text = f" --- page {page} ---" if page else ""
            answer = self._clean_answer_text(snippet)
            lines.append(f"**来源：** `{chunk.relative_path}`{page_text}\n\n{answer}")
        return "\n\n---\n\n".join(lines)

    def _snippet(self, text: str, question: str, max_len: int = 260) -> str:
        query_terms = [term for term in tokenize(question) if len(term) >= 2]
        compact = re.sub(r"\s+", " ", text).strip()
        if len(compact) <= max_len:
            return compact
        positions = [compact.lower().find(term.lower()) for term in query_terms]
        positions = [pos for pos in positions if pos >= 0]
        center = min(positions) if positions else 0
        start = max(center - max_len // 3, 0)
        end = min(start + max_len, len(compact))
        return ("..." if start else "") + compact[start:end].strip() + ("..." if end < len(compact) else "")

    def _page_label(self, text: str) -> str | None:
        match = re.search(r"---\s*page\s+(\d+)\s*---", text, flags=re.IGNORECASE)
        return match.group(1) if match else None

    def _clean_answer_text(self, text: str) -> str:
        text = re.sub(r"---\s*page\s+\d+\s*---", " ", text, flags=re.IGNORECASE)
        return re.sub(r"\s+", " ", text).strip()

    def _meaningful_query_term(self, term: str) -> bool:
        return len(term) >= 2 and term not in QUERY_STOPS

    def _min_coverage(self, term_count: int, strict: bool) -> float:
        if term_count <= 2:
            return 0.5 if strict else 0.34
        return 0.22 if strict else 0.15

    def _intent_bonus(self, question: str, text: str) -> float:
        compact_question = re.sub(r"\s+", "", question.lower())
        compact_text = re.sub(r"\s+", "", text.lower())
        bonus = 0.0
        if "密码" in compact_question and any(word in compact_question for word in ("重置", "忘记", "找回", "修改")):
            for phrase in ("重置密码", "忘记了用户密码", "系统密码遗忘", "passwd用户名", "recoverymode", "恢复模式"):
                if phrase.lower() in compact_text:
                    bonus += 0.18
            if "管理员密码" in compact_text and "重置密码" not in compact_text:
                bonus -= 0.10
        if "试用" in compact_question:
            for phrase in ("试用期", "可以一直使用", "365天", "1年试用期"):
                if phrase in compact_text:
                    bonus += 0.12
        return bonus

    def _chunks_for_scope(self, scope: str) -> list[Chunk]:
        if normalize_scope(scope) != "kylin":
            return self.chunks
        prefix = OFFICIAL_SUBDIR + "/"
        return [
            chunk
            for chunk in self.chunks
            if chunk.relative_path == OFFICIAL_SUBDIR or chunk.relative_path.startswith(prefix)
        ]


def ensure_dirs() -> None:
    DOCUMENT_DIR.mkdir(parents=True, exist_ok=True)
    OFFICIAL_DIR.mkdir(parents=True, exist_ok=True)
    OTHER_DIR.mkdir(parents=True, exist_ok=True)
    TEXT_DIR.mkdir(parents=True, exist_ok=True)


def upload_destination(destination: str | None) -> tuple[Path, str]:
    if destination == "official":
        return OFFICIAL_DIR, OFFICIAL_SUBDIR
    return OTHER_DIR, OTHER_SUBDIR


def normalize_scope(scope: str | None) -> str:
    return "kylin" if scope == "kylin" else "all"


def missing_answer(scope: str) -> str:
    if normalize_scope(scope) == "kylin":
        return "Document_Save/Document_official 中不存在相关回答。是否允许联网或者调用模型通用知识继续查找？"
    return "文档中不存在相关回答。是否允许联网或者调用模型通用知识继续查找？"


def load_manifest() -> list[dict]:
    if not MANIFEST.exists():
        return []
    data = json.loads(MANIFEST.read_text(encoding="utf-8"))
    return data if isinstance(data, list) else []


def build_index_from_document_save() -> dict:
    ensure_dirs()
    if TEXT_DIR.exists():
        shutil.rmtree(TEXT_DIR)
    TEXT_DIR.mkdir(parents=True, exist_ok=True)

    manifest = []
    for path in sorted(DOCUMENT_DIR.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(DOCUMENT_DIR)
        project_rel = path.relative_to(ROOT)
        rec = {
            "path": normalize_path(project_rel),
            "relative_path": str(rel),
            "extension": path.suffix.lower(),
            "size": path.stat().st_size,
        }
        if should_skip(path):
            rec["status"] = "skipped_binary_or_metadata"
            manifest.append(rec)
            continue
        text, error = extract_text(path)
        if text:
            text_path = TEXT_DIR / text_filename(path)
            text_path.write_text(f"SOURCE: {path}\nRELATIVE: {rel}\n\n{text}\n", encoding="utf-8")
            rec.update({"status": "indexed", "text_file": normalize_path(text_path.relative_to(ROOT)), "chars": len(text)})
        else:
            rec.update({"status": "error" if error else "empty_text", "error": error or "未提取到可用文本", "chars": 0})
        manifest.append(rec)

    MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    indexed = sum(1 for item in manifest if item.get("status") == "indexed")
    skipped = sum(1 for item in manifest if item.get("status", "").startswith("skipped"))
    errors = sum(1 for item in manifest if item.get("status") == "error")
    return {"indexed_files": indexed, "skipped_files": skipped, "error_files": errors}


def should_skip(path: Path) -> bool:
    if path.name in SKIP_NAMES:
        return True
    suffix = path.suffix.lower()
    if suffix in SKIP_EXTENSIONS:
        return True
    return suffix not in SUPPORTED_EXTENSIONS


def strip_text_header(text: str) -> str:
    return re.sub(r"^SOURCE:.*?\nRELATIVE:.*?\n\n", "", text, count=1, flags=re.S)


def project_path(value: str | Path) -> Path:
    path = Path(value)
    if path.is_absolute():
        return path
    return ROOT / path


def normalize_path(path: Path) -> str:
    return path.as_posix()


def safe_filename(filename: str) -> str:
    name = Path(filename or "document").name
    name = re.sub(r"[\\/:\0]+", "_", name).strip() or "document"
    return name


def unique_path(path: Path) -> Path:
    if not path.exists():
        return path
    stem, suffix = path.stem, path.suffix
    for index in range(1, 1000):
        candidate = path.with_name(f"{stem}-{index}{suffix}")
        if not candidate.exists():
            return candidate
    raise RuntimeError("无法生成唯一文件名")


def text_filename(path: Path) -> str:
    digest = hashlib.sha1(str(path).encode("utf-8")).hexdigest()[:12]
    stem = re.sub(r"[^A-Za-z0-9_.\-\u4e00-\u9fff]+", "_", path.stem)
    return f"{digest}_{stem}.txt"


def extract_text(path: Path) -> tuple[str, str | None]:
    ext = path.suffix.lower()
    try:
        if ext == ".pdf":
            return extract_pdf(path)
        if ext == ".docx":
            return extract_docx(path)
        if ext == ".doc":
            return extract_doc(path)
        if ext == ".xlsx":
            return extract_xlsx(path)
        if ext == ".pptx":
            return extract_pptx(path)
        if ext in {".txt", ".md", ".markdown", ".sh", ".service", ".csv", ".tsv", ".log", ".json", ".yaml", ".yml", ".ini", ".conf"}:
            return extract_plain(path), None
    except Exception as exc:
        return "", str(exc)
    return "", f"暂不支持该文件类型：{ext or '无扩展名'}"


def extract_plain(path: Path) -> str:
    for encoding in ("utf-8", "utf-8-sig", "utf-16", "gb18030", "big5"):
        try:
            return clean_text(path.read_text(encoding=encoding, errors="strict"))
        except UnicodeError:
            continue
    return clean_text(path.read_text(encoding="utf-8", errors="ignore"))


def extract_pdf(path: Path) -> tuple[str, str | None]:
    try:
        from pypdf import PdfReader
    except Exception:
        pdftotext = shutil.which("pdftotext")
        if pdftotext:
            result = subprocess.run([pdftotext, "-layout", str(path), "-"], capture_output=True, text=True, timeout=60)
            if result.returncode == 0 and result.stdout.strip():
                return clean_text(result.stdout), None
            return clean_text(result.stdout), result.stderr.strip() or "pdftotext 转换失败"
        return extract_pdf_strings(path), "缺少 pypdf/pdftotext，已尝试从 PDF 内部提取可读字符串"
    reader = PdfReader(str(path))
    parts = []
    for page_number, page in enumerate(reader.pages, 1):
        text = page.extract_text() or ""
        if text.strip():
            parts.append(f"--- page {page_number} ---\n{text}")
    return clean_text("\n\n".join(parts)), None


def extract_pdf_strings(path: Path) -> str:
    data = path.read_bytes()
    chunks = []
    for raw in re.findall(rb"\((.{4,}?)\)", data, flags=re.S):
        raw = raw.replace(rb"\\n", b"\n").replace(rb"\\r", b"\n").replace(rb"\\t", b"\t")
        for encoding in ("utf-8", "gb18030", "latin-1"):
            try:
                chunks.append(raw.decode(encoding))
                break
            except UnicodeDecodeError:
                continue
    if chunks:
        return clean_text("\n".join(chunks))
    printable = re.findall(rb"[\x09\x0a\x0d\x20-\x7e]{6,}", data)
    return clean_text("\n".join(part.decode("latin-1", errors="ignore") for part in printable))


def extract_docx(path: Path) -> tuple[str, str | None]:
    try:
        import docx

        document = docx.Document(str(path))
        parts = [paragraph.text for paragraph in document.paragraphs if paragraph.text.strip()]
        for table in document.tables:
            for row in table.rows:
                cells = [cell.text.strip().replace("\n", " / ") for cell in row.cells]
                if any(cells):
                    parts.append(" | ".join(cells))
        return clean_text("\n".join(parts)), None
    except Exception:
        return extract_docx_zip(path), None


def extract_docx_zip(path: Path) -> str:
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    with zipfile.ZipFile(path) as archive:
        xml = ET.fromstring(archive.read("word/document.xml"))
    parts = [node.text for node in xml.findall(".//w:t", ns) if node.text]
    return clean_text("\n".join(parts))


def extract_doc(path: Path) -> tuple[str, str | None]:
    textutil = shutil.which("textutil")
    if not textutil:
        return "", "当前系统缺少 textutil，无法解析旧版 .doc；建议转换为 .docx 后放入 Document_Save"
    result = subprocess.run([textutil, "-convert", "txt", "-stdout", str(path)], capture_output=True, text=True, timeout=60)
    if result.returncode != 0:
        return clean_text(result.stdout), result.stderr.strip() or "textutil 转换失败"
    return clean_text(result.stdout), None


def extract_xlsx(path: Path) -> tuple[str, str | None]:
    try:
        import openpyxl
    except Exception:
        return "", "缺少 openpyxl，无法解析 XLSX"
    workbook = openpyxl.load_workbook(str(path), data_only=False, read_only=True)
    parts = []
    for sheet in workbook.worksheets:
        parts.append(f"[sheet {sheet.title}]")
        for row in sheet.iter_rows(values_only=True):
            values = ["" if value is None else str(value) for value in row]
            while values and values[-1] == "":
                values.pop()
            if any(value.strip() for value in values):
                parts.append(" | ".join(values))
    return clean_text("\n".join(parts)), None


def extract_pptx(path: Path) -> tuple[str, str | None]:
    ns = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main"}
    parts = []
    with zipfile.ZipFile(path) as archive:
        slides = sorted(name for name in archive.namelist() if name.startswith("ppt/slides/slide") and name.endswith(".xml"))
        for slide in slides:
            xml = ET.fromstring(archive.read(slide))
            values = [node.text for node in xml.findall(".//a:t", ns) if node.text]
            if values:
                parts.append(f"[{Path(slide).stem}]\n" + "\n".join(values))
    return clean_text("\n\n".join(parts)), None
