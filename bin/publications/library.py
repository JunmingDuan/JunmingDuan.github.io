"""Read JabRef records and edit only named fields, never reserialize the library."""
import os
import re
import shutil
import tempfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LIBRARY = ROOT.parent / "references.bib"
PAPERS = ROOT.parent / "Research/Papers"
WEB = ROOT / "_bibliography/my_publications.bib"
CV = ROOT / "CV_en"

HEADER = re.compile(r"(?m)^[ \t]*@(\w+)\s*\{\s*([^\s,{}]+)\s*,")
FIELD = re.compile(r"([\w+.-]+)\s*=\s*")


def closing(text, pos):
    """Index after a nested braced or quoted value, including escaped braces."""
    quoted = text[pos] == '"'
    depth = 0 if quoted else 1
    for tok in re.finditer(r'\\.|[{}"]', text[pos+1:]):
        c = tok.group()
        if c == '{':
            depth += 1
        elif c == '}':
            depth -= 1
            if not quoted and depth == 0:
                return pos + 2 + tok.start()
        elif c == '"' and quoted and depth == 0:
            return pos + 2 + tok.start()
    raise ValueError("未闭合的括号或引号")


class Entry(dict):
    def __init__(self, text, header):
        self.kind = header[1].lower()
        self.key = header[2]
        self.spans = {}
        i = header.end()
        while True:
            i = re.compile(r"(?:[\s,]|%[^\n]*)*").match(text, i).end()
            if text[i:i+1] == "}":
                self.end = i
                return
            m = FIELD.match(text, i)
            if not m or m[1].lower() in self:
                raise ValueError(f"{self.key} 字段格式异常或重复，位置 {i}")
            name, pos = m[1].lower(), m.end()
            if text[pos:pos+1] in ('{', '"'):
                i = closing(text, pos)
                self[name] = text[pos+1:i-1].strip()
            else:
                i = re.compile(r'[^\s,}#]+').match(text, pos).end()
                self[name] = text[pos:i]
            self.spans[name] = (m.start(), pos, i)

    def edits(self, text, changes):
        extra = []
        for key, value in changes.items():
            if self.get(key) == value:
                continue
            if key in self.spans:
                start, pos, end = self.spans[key]
                if value is None:
                    if text[end:end+1] == ',':
                        end += 1
                    line = text.rfind('\n', 0, start) + 1
                    after = re.compile(r'[ \t]*\r?\n').match(text, end)
                    if not text[line:start].strip() and after:
                        start, end = line, after.end()
                    yield start, end, ""
                else:
                    yield pos, end, "{" + value + "}"
            elif value is not None:
                extra.append(f"  {key:<14} = {{{value}}},")
        if extra:
            last = max(span[2] for span in self.spans.values())
            if not text[last:self.end].lstrip().startswith(","):
                yield last, last, ","
            nl = "\r\n" if "\r\n" in text else "\n"
            yield self.end, self.end, ("" if text[self.end-1] == "\n" else nl) + nl.join(extra) + nl


def entries(text, personal=True):
    heads = list(HEADER.finditer(text))
    result = {}
    for i, h in enumerate(heads):
        if h[1].lower() in {"comment", "string", "preamble"}:
            continue
        limit = heads[i+1].start() if i+1 < len(heads) else len(text)
        if personal and "My publications" not in text[h.end():limit]:
            continue
        e = Entry(text, h)
        if personal and "My publications" not in [x.strip() for x in e.get("groups", "").split(",")]:
            continue
        if e.key in result:
            raise ValueError(f"重复引用键 {e.key}")
        result[e.key] = e
    if personal and not result:
        raise ValueError("未找到 My publications，停止生成以保护原文件")
    return result


def patch(text, records, updates):
    edits = [change for k, fields in updates.items() for change in records[k].edits(text, fields)]
    for start, end, value in sorted(edits, reverse=True):
        text = text[:start] + value + text[end:]
    new = entries(text)
    if new.keys() != records.keys():
        raise ValueError("个人条目集合发生意外变化")
    for k, old in records.items():
        want = {**old, **updates.get(k, {})}
        if new[k] != {name: value for name, value in want.items() if value is not None}:
            raise ValueError(f"{k} 写入校验失败")
    return text


def save(path, data, original=None):
    """Stage beside the destination. For the master, back up and detect concurrent edits."""
    if isinstance(data, str):
        data = data.encode()
    if path.exists() and path.read_bytes() == data:
        return
    if path.is_symlink():
        raise ValueError(f"拒绝覆盖符号链接 {path}")
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        f.write(data)
    try:
        if path.exists():
            shutil.copymode(path, tmp)
        if original is not None:
            folder = path.parent / "publication-backups"
            folder.mkdir(mode=0o700, exist_ok=True)
            backup = folder / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
            backup.mkdir(mode=0o700)
            (backup / path.name).write_bytes(original.encode())
            print(f"备份 {backup / path.name}")
            if path.read_bytes() != original.encode():
                raise ValueError("主库在运行期间被修改，已停止写入，请重新运行")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def arxiv(e):
    for raw in (e.get('arxiv'), e.get('eprint'), e.get('doi'), e.get('url')):
        if not raw:
            continue
        m = re.fullmatch(r'(?i)(?:arxiv:|10\.48550/arxiv\.|https?://arxiv\.org/abs/)?'
                         r'(\d{4}\.\d{4,5}|[a-z.-]+/\d{7})(v\d+)?', raw.strip())
        if m:
            return m[1] + (m[2] or '')
    return ""


def base_id(e):
    return re.sub(r"v\d+$", "", arxiv(e))


def state(e):
    value = re.sub(r'[\s_-]', '', e.get("pubstate", "")).lower()
    if value:
        if value not in {"inpreparation", "submitted", "preprint", "accepted", "inpress", "published"}:
            raise ValueError(f"{e.key} 未识别的 pubstate: {value}")
        return value
    journal = e.get("journal") or e.get("journaltitle", "")
    if journal.lower() == "in preparation":
        return "inpreparation"
    if e.kind == 'article' and journal and (e.get("volume") or e.get("pages") or
                                          (e.get("doi") and not e["doi"].lower().startswith("10.48550/"))):
        return "published"
    if arxiv(e) or e.kind == "misc":
        return "preprint"
    raise ValueError(f"{e.key} 缺少出版信息，请指定 pubstate")


def papers(records):
    result = [e for e in records.values() if e.kind in {"article", "misc", "unpublished", "online"}]
    if not result:
        raise ValueError("论文列表为空，原文件未改动")
    seen = {}
    for e in result:
        for id_ in (base_id(e), e.get('doi', '').lower()):
            if id_ and id_ in seen:
                raise ValueError(f"同一论文重复出现 {seen[id_]} / {e.key} ({id_})")
            if id_:
                seen[id_] = e.key
    return result
