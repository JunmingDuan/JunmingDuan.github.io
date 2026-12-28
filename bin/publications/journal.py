"""Conservative first-page extraction from local publisher PDFs attached in JabRef."""
import hashlib
import re
import subprocess

from library import LIBRARY

# Keep actual compound words when joining PDF line breaks. Other splits need
# evidence from the existing abstract or the local manuscript.
def join_lines(text, reference):
    reference = reference.casefold()

    def unsplit(match):
        a, b = match.groups()
        if b == "and":
            return a + "- " + b
        if (a + "-" + b).casefold() in reference or b[0].isupper():
            return a + "-" + b
        if (a + b).casefold() in reference:
            return a + b
        raise ValueError(f"PDF 断词不确定 {a}-{b}")

    text = re.sub(r'\xad\s*', '', text)
    text = re.sub(r'([A-Za-z]+)-\n([A-Za-z]+)', unsplit, text)
    return ' '.join(text.split())


def extract(text, e, reference):
    doi = e["doi"].lower()
    text = text.translate(str.maketrans({"ﬀ":"ff", "ﬁ":"fi", "ﬂ":"fl", "ﬃ":"ffi", "ﬄ":"ffl"}))
    compact = re.sub(r"\s+", "", text.lower())
    if not re.search(r"(?i)(?:doi\.org/|doi[.:]\s*)" + re.escape(doi) + r"(?![\da-z])", text):
        raise ValueError("PDF 首页 DOI 不符")
    if re.search(r"(?i)accepted manuscript|journal pre-proof|uncorrected proof|supplementary materials?:|arxiv:", text[:850]):
        raise ValueError("可能为投稿稿、校样或补充材料")
    if not re.search(r"(?i)ScienceDirect|Elsevier|global-science press|global-sci\.org|AIAA JOURNAL|epubs\.siam\.org|global science press", text):
        raise ValueError("未确认期刊出版标记")
    if not e.get("volume") or e["volume"] not in text or "duan" not in compact:
        raise ValueError("卷号或作者不符")
    if doi.startswith("10.2514/"):
        start = re.search(r'(?im)^https://doi\.org/' + re.escape(doi) + r'\s*\n', text)
    else:
        start = re.search(r"(?im)\b(?:abstract|a b s t r a c t)[.:]?\s+", text)
    if not start:
        raise ValueError("未定位到摘要标题")
    block = text[start.end():]
    # ScienceDirect's two-column headers may precede the abstract in reading order.
    if block.startswith(("Article history:", "Keywords:")):
        paragraph = re.search(r"(?m)^[A-Z][^\n]{57,}", block)
        if not paragraph:
            raise ValueError("无法区分关键词和摘要")
        block = block[paragraph.start():]
    stop = re.search(r"(?im)^(?:©|Key ?words[.:]|(?:AMS|Mathematics) subject class|1\. Introduction\b|Nomenclature\b)", block)
    if not stop:
        raise ValueError("未定位到摘要结尾")
    result = join_lines(block[:stop.start()], reference)
    if (not 150 <= len(result) <= 5000 or not result.endswith(".") or
            re.search(r'@|https?://|[\x00-\x1f�]|[A-Za-z]{35}|[{}\\]|Keywords:|Received \d|[Aa]rticle history', result)):
        raise ValueError("摘要边界或 PDF 文本异常")
    # Restore symbols that Poppler flattens in the documented journal layouts.
    return (result.replace("M3D-C1", "M3D-C$^1$").replace("𝑀 ⩾ 2", r"$M \geqslant 2$")
            .replace("𝑀", "$M$"))


def attachment(e):
    """Resolve the main PDF from JabRef's file field, excluding supplementary files."""
    paths = []
    for field in e.get("file", "").split(";"):
        match = re.search(r'(?i)(?:^|:)([^:]+\.pdf)(?::[^:]*)?$', field)
        if match and not re.search(r'(?i)(?:^|[-_ ])supp(?:lement\w*)?\.pdf$', match[1]):
            paths.append(LIBRARY.parent / match[1])
    if not paths:
        return None
    if len(paths) != 1:
        raise ValueError("请核对期刊 PDF 附件")
    return paths[0]


def verification_mark(e, abstract, *, manual=False):
    """Bind a checked abstract to its publication and attachment without reading PDF bytes."""
    if not abstract:
        return None
    path = attachment(e)
    if not manual and not (path and e.get("doi")):
        return None
    fields = ["doi", "title", "journal", "journaltitle", "fjournal", "volume", "pages", "year", "date"]
    parts = [e.get(name, "") for name in fields] + [abstract]
    if path:
        info = path.stat()
        parts.extend([str(path), str(info.st_size), str(info.st_mtime_ns)])
    digest = hashlib.sha256("\0".join(parts).encode()).hexdigest()[:32]
    return ("manual-v1-" if manual else "pdf-v1-") + digest


def published(e, reference):
    """Return only a uniquely identified version of record. Never send a PDF off-device."""
    path = attachment(e)
    if not path:
        return None
    if not e.get("doi"):
        raise ValueError("请核对期刊 PDF 附件及 DOI")
    args = ["pdftotext", "-f", "1", "-l", "1"]
    if not e["doi"].startswith("10.2514/"):
        args.append("-raw")
    result = subprocess.run([*args, str(path), "-"], capture_output=True, timeout=20)
    if result.returncode:
        raise ValueError("无法读取期刊 PDF")
    return extract(result.stdout.decode("utf-8"), e, reference)
