"""Compare public arXiv metadata with the author's manuscripts, without running TeX."""
import difflib
import re
import subprocess
import time
import unicodedata
import xml.etree.ElementTree as ET

from journal import published, verification_mark
from library import PAPERS, base_id, closing, state
from render import date as display_date, web_text

REMIND_FROM_YEAR = 2025


def online(ids):
    found = {}
    ids = sorted(set(ids) - {""})
    for i in range(0, len(ids), 50):
        if i:
            time.sleep(3)
        chunk = ids[i:i+50]
        url = ("https://export.arxiv.org/api/query?id_list=" +
               ",".join(chunk) + f"&max_results={len(chunk)}")
        try:
            raw = subprocess.check_output(["curl", "-qfsSL", "--proto", "=https", "--max-time", "45",
                                           "-A", "PublicationsSync/1.0 (+https://junmingduan.github.io/)", url])
            found.update(read_feed(raw))
        except (subprocess.CalledProcessError, ET.ParseError, OSError):
            print("arXiv 查询失败，请稍后重试。本次只按已核实的正式版或无 arXiv 编号的补全规则更新。")
            break
    return found


def read_feed(raw):
    found = {}
    for item in ET.fromstring(raw).findall("{*}entry"):
        version = item.findtext("{*}id", "").split("/abs/")[-1]
        names = [a.findtext("{*}name", "") for a in item.findall("{*}author")]
        summary = " ".join(item.findtext("{*}summary", "").split())
        if summary and any("duan" in name.lower() for name in names):
            found[re.sub(r"v\d+$", "", version)] = (version, item.findtext("{*}title", ""), summary)
    return found


def clean(s):
    s = re.sub(r'\\(?:text)?color\{[^{}]*\}|\\(?:bfseries|normalfont|large)\b', '', s)
    s = re.sub(r'\\(?:revself|revised|emph|textit|textbf|textrm)\s*(?=\{)', '', s)
    s = s.replace(r"\'e", "é").replace(r"\%", "%").replace(r"\&", "&")
    s = re.sub(r'\\\\|\\[,;! ]|~', ' ', s)
    return ' '.join(s.split())


def title_key(s):
    return re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKD", clean(s)).lower())


def normalized(s):
    """Comparison text only. Keep numbers, signs, formula structure and letter case."""
    s = unicodedata.normalize("NFC", clean(s))
    s = s.translate(str.maketrans({"−": "-", "‐": "-", "‑": "-", "–": "-", "—": "-",
                                  "ﬁ": "fi", "ﬂ": "fl", "ﬀ": "ff", "\xad": "", "\u200b": ""}))
    s = re.sub(r"\\(?:quad|qquad|enspace|thinspace)\b|\\:", " ", s)
    s = re.sub(r"\\(?:leqslant|leq|le)\b|<=", "≤", s)
    s = re.sub(r"\\(?:geqslant|geq|ge)\b|>=", "≥", s)
    s = re.sub(r"\\(?:neq|ne)\b|!=", "≠", s)
    s = re.sub(r"\\delta\b", "δ", s)
    s = re.sub(r"\\(?:left|right|bigl|bigr|Bigl|Bigr|displaystyle)\b", "", s)
    s = re.sub(r"\\[\(\)\[\]]|\${1,2}", "$", s)
    s = re.sub(r'([_^])\s*\{\s*([A-Za-z0-9])\s*\}', r'\1\2', s)
    parts = s.split("$")
    for i, part in enumerate(parts):
        if i % 2:
            # Within math even a comma, a minus or a pair of brackets can matter.
            parts[i] = re.sub(r"\s+", "", part)
        else:
            part = part.replace("{", "").replace("}", "").replace("’", "'")
            part = re.sub(r"\b([A-Za-z]+)'([a-z]+)\b", r"\1\2", part)
            part = re.sub(r"(?i)\b(one|two|three)[ -]+dimensional\b",
                          lambda m: {"one": "1D", "two": "2D", "three": "3D"}[m[1].lower()], part)
            # Word hyphenation is editorial. Leave signs and ranges such as -2 and 1-3.
            part = re.sub(r"(?<=[A-Za-z]{2})\s*-+\s*(?=[A-Za-z]{2})", " ", part)
            part = re.sub(r"\.(?!\d)", " ", part)
            part = re.sub(r"""[,;:!?“”‘"'()\[\]，。、；：！？（）]""", " ", part)
            part = re.sub(r"\b(semi|multi|non)[ -]+(?=[a-z])", r"\1", part)
            parts[i] = part
    result = " ".join(" ".join(parts).split())
    return re.sub(r"\s*([=≥≤≠<>+^_])\s*", r"\1", result)


def tex_arg(src, name):
    m = re.search(r'\\' + name + r'\*?\s*(?:\[[^\]]*\]\s*)?\{', src)
    if not m:
        return ""
    return src[m.end():closing(src, m.end()-1)-1]


def read_tex(path):
    raw = path.read_bytes()
    for encoding in ("utf-8", "gb18030", "cp1252"):
        try:
            src = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise ValueError("无法识别 TeX 文件编码")
    return re.sub(r"(?m)(?<!\\)%[^\n]*", "", src)


def manuscript(path):
    src = read_tex(path)
    m = re.search(r'\\begin\{abstract\}(.*?)\\end\{abstract\}', src, re.S)
    abstract = m[1] if m else tex_arg(src, "abstract")
    if not abstract:
        return None
    # SIAM's main files often keep the title and authors in a shared preamble.
    for include in re.findall(r'\\input\{([\w.-]+)\}', src.split(r'\begin{document}')[0]):
        file = path.parent / (include if include.endswith(".tex") else include + ".tex")
        if file.is_file() and not file.is_symlink():
            src += "\n" + read_tex(file)
    title = re.split(r'\\(?:thanks|footnote|tnoteref|tnotemark)\b', tex_arg(src, "title"))[0]
    front = re.split(r'\\(?:begin\{abstract\}|abstract\{)', src)[0]
    abstract = re.split(r'\\(?:keywords|subclass|PACS|MSC)\b', abstract)[0]
    return title_key(title), clean(abstract), bool(re.search(r"(?i)\bduan\b", front + tex_arg(src, "author")))


def index(root):
    # Restrict discovery to manuscript directories. Do not treat arXiv copies as evidence.
    result = {}
    for doc in sorted(root.glob("*/*/Doc")):
        if doc.relative_to(root).parts[0] == "unpublished":
            continue
        candidates = list(doc.glob("*.tex"))
        if not candidates:
            candidates = list(doc.glob("*/main.tex"))
        for path in candidates:
            if re.search(r"arxiv|supplement|backup|reply|response|cover", path.name, re.I):
                continue
            try:
                info = manuscript(path)
            except (OSError, ValueError):
                continue
            if info and info[0] and info[2]:
                result.setdefault(info[0], []).append((path, info[1]))
    return result


def locate(e, sources, root):
    if e.get("texfile"):
        p = (root / e["texfile"]).resolve()
        if root.resolve() not in p.parents or p.suffix != ".tex":
            raise ValueError("texfile 必须指向论文目录内的 .tex 文件")
        info = manuscript(p)
        if not info:
            raise ValueError("指定的 texfile 中未找到摘要")
        return p, info[1]
    matches = sources.get(title_key(e["title"]), [])
    # Avoid treating dated snapshots as separate candidates if the undated main file exists.
    if len(matches) > 1:
        paths = {p for p, _ in matches}
        matches = [(p, a) for p, a in matches if not any(
            q != p and q == p.with_name(re.sub(r'[_-]?20\d{6}\.tex$', '.tex', p.name))
            for q in paths)]
    if len(matches) != 1:
        paths = ", ".join(str(p.relative_to(root)) for p, _ in matches)
        raise ValueError(f"请指定 texfile，候选 {paths}" if matches else "未匹配到主稿，可指定 texfile")
    return matches[0]


def difference(a, b, left="arXiv", right="正式版"):
    x, y = normalized(a).split(), normalized(b).split()
    changes = []
    for kind, i, j, k, l in difflib.SequenceMatcher(None, x, y, autojunk=False).get_opcodes():
        if kind != "equal":
            changes.append(f"    {left} «{' '.join(x[i:j]) or '∅'}» → {right} «{' '.join(y[k:l]) or '∅'}»")
    return "\n".join(changes)


def audit(items, feed=None, root=PAPERS, detail=False, *, website=None, verified=None):
    """Collect verified marks for the caller to commit after checking the web export."""
    if feed is None:
        feed = online([base_id(e) for e in items if state(e) != "inpreparation"])
    sources = index(root)
    changes, notices = {}, []
    compared = eligible = reused = 0
    for e in items:
        aid, status = base_id(e), state(e)
        if status == "inpreparation":
            continue
        current = e.get("abstract", "")
        local = remote = final = ""
        mark = e.get("abstractverified", "")
        if (status == "published" and mark and current and website is not None
                and website.get(e.key, {}).get("abstract") == web_text(current)):
            try:
                if mark == verification_mark(e, current, manual=mark.startswith("manual-v1-")):
                    final = current
                    reused += 1
            except (OSError, ValueError):
                pass
        if aid and aid in feed:
            version, title, summary = feed[aid]
            if difflib.SequenceMatcher(None, title_key(title), title_key(e["title"])).ratio() >= .65:
                remote = summary
        if not final and (aid or not current):
            try:
                _, local = locate(e, sources, root)
                if re.search(r'\\(?:input|include)\b', local):
                    local = ""
            except (OSError, ValueError):
                local = ""

        if status == "published":
            compare_versions = bool(aid) and display_date(e)[0] >= REMIND_FROM_YEAR
            if compare_versions:
                eligible += 1
            if not final:
                try:
                    final = published(e, " ".join([local, remote, current]))
                    if final and verified is not None:
                        mark = verification_mark(e, final)
                except (OSError, ValueError, subprocess.TimeoutExpired):
                    # An unreadable attachment must not cause a fallback overwrite.
                    continue
            if verified is not None and final and mark:
                verified[e.key] = mark

            # Only a verified pair can produce a content reminder, even with --diff.
            if compare_versions and final and remote:
                compared += 1
                diff = difference(remote, final, "arXiv", "正式版")
                if diff:
                    notices.append(e.key)
                    print(f"[提醒] {version} {e.key} 的 arXiv 摘要与正式版有内容差异")
                    if detail:
                        print(diff)

        # Source selection is independent of reminders and their year cutoff.
        if final:
            abstract, source = final, "正式版"
        elif remote and local and normalized(remote) == normalized(local) and (
                status != "published" or not current):
            if normalized(current) == normalized(remote):
                continue
            abstract, source = remote, "arXiv 与主稿一致"
        elif not aid and status == "published" and not current and local:
            abstract, source = local, "本地主稿"
        else:
            continue
        if abstract != current:
            changes[e.key] = {"abstract": abstract}
            print(f"[可写入] {e.key}（{source}）")
    print(f"摘要核对：复用 {reused} 篇正式版核验结果，{REMIND_FROM_YEAR} 年起 arXiv 与正式版已比对 {compared}/{eligible} 篇，"
          f"{len(changes)} 条可写入，{len(notices)} 条提醒")
    return changes, notices
