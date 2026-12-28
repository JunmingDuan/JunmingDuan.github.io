"""Derive both outputs from the same ordered papers and public metadata."""
import calendar
import re
import subprocess
import tempfile
from pathlib import Path

from library import CV, ROOT, arxiv, entries, save, state

# Match the existing English spelling of these coauthors without duplicating author lists.
GIVEN_NAMES = {("Tang", "Hua Zhong"): "Huazhong", ("Li", "Shang Ting"): "Shangting",
               ("Zhang", "Zhi Hao"): "Zhihao"}


def authors(e):
    """Return (given, family, is_self, corresponding) in the original author order."""
    out = []
    star = e.get("corresponding", "").strip().lower()
    for i, name in enumerate(re.split(r'\s+and\s+', e.get("displayauthor") or e["author"]), 1):
        name = name.strip().replace("*", "")
        if "," in name:
            last, first = (s.strip() for s in name.split(",", 1))
        elif name.lower().startswith("duan "):
            last, first = name.split(None, 1)
        else:
            first, _, last = name.rpartition(" ")
        first = GIVEN_NAMES.get((last, first), first)
        mine = last.lower() == 'duan' and ''.join(first.lower().split()) == 'junming'
        if mine:
            first, last = "Junming", "Duan"
        out.append((first, last, mine, (mine and star == "true") or str(i) in star.split()))
    if sum(a[2] for a in out) != 1:
        raise ValueError(f"{e.key} 本人姓名不明确，请检查 author 或设置 displayauthor")
    return out


def journal(e):
    return e.get("fjournal") or e.get("journaltitle") or e.get("journal", "")


def article(e):
    return state(e) in ("published", "accepted", "inpress")


def date(e):
    d = (None if article(e) else e.get("arxivdate")) or e.get('date', '')
    y, _, m = d.partition("-")
    y = y or e.get('year', '')
    m = m[:2] or e.get('month', '')
    if m and not m.isdigit():
        m = next((i for i, name in enumerate(calendar.month_abbr) if name.lower() == m[:3].lower()), 0)
    return int(y or 0), int(m or 0)


def ordered(items):
    def sort_key(e):
        page = re.search(r"\d+", e.get("pages", ""))
        y, m = date(e)
        return article(e), state(e) == "inpreparation", -y, -m, -int(page[0]) if page else 0
    return sorted(items, key=sort_key)


MATH = re.compile(r'((?<!\\)\$\$.*?(?<!\\)\$\$|(?<!\\)\$.*?(?<!\\)\$|\\\(.*?\\\)|\\\[.*?\\\])', re.S)


def web_text(s):
    # Jekyll-Scholar's latex filter consumes math delimiters. Convert only prose.
    parts = MATH.split(s)
    for i in range(0, len(parts), 2):
        parts[i] = (parts[i].replace("{", "").replace("}", "").replace(r"\'e", "é")
                    .replace(r"\&", "&").replace(r"\%", "%").replace("--", "–"))
    return "".join(parts)


def web_data(items):
    blocks = ["% Generated from the My publications group by update_bib.sh. Do not edit."]
    for e in items:
        names = [f"{last}{'*' if star else ''}, {first}" for first,last,_,star in authors(e)]
        fields = {"author": web_text(" and ".join(names)), "title": web_text(e["title"])}
        y, m = date(e)
        if article(e):
            fields["journal"] = web_text(journal(e))
            for k in ("volume", "number", "pages", "doi"):
                if e.get(k) and not e[k].lower().startswith("10.48550/arxiv."):
                    fields[k] = web_text(e[k]) if k == "pages" else e[k]
            if not e.get("doi") and e.get("url", "").startswith(("https://", "http://")):
                fields["html"] = e["url"]
            if state(e) in ("accepted", "inpress"):
                fields["note"] = "accepted" if state(e) == "accepted" else "in press"
        if state(e) == "inpreparation":
            fields["additional_info"] = "in preparation"
        else:
            if y:
                fields["year"] = str(y)
            if m:
                fields["month"] = str(m)
            if arxiv(e):
                fields["arxiv"] = arxiv(e)
            abstract = e.get("abstract")
            if abstract:
                fields["abstract"] = web_text(abstract)
        kind = "Article" if article(e) else "Misc"
        lines = ["@" + kind + "{" + e.key + ","]
        lines.extend(f"  {k:<15} = {{{v}}}," for k,v in fields.items())
        blocks.append("\n".join(lines + ["}"]))
    result = "\n\n".join(blocks) + "\n"
    if list(entries(result, personal=False)) != [e.key for e in items]:
        raise ValueError("网页数据校验失败")
    return result


def tex(s):
    parts = MATH.split(s)
    for i in range(0, len(parts), 2):
        parts[i] = re.sub(r"(?<!\\)([&%#_])", r"\\\1", parts[i].replace("–", "--"))
    return "".join(parts)


def cv_item(e):
    names = []
    for first, last, mine, star in authors(e):
        name = tex(f"{first} {last}") + (r"\textsuperscript{*}" if star else "")
        style = "pubauthorselfstyle" if mine else "pubauthorstyle"
        names.append(f"\\{style}{{{name}}}")
    by = names[0] if len(names) == 1 else ", ".join(names[:-1]) + (", and " if len(names)>2 else " and ") + names[-1]
    title = tex(e["title"])
    y, _ = date(e)
    status = state(e)
    if article(e):
        url = "https://doi.org/" + e["doi"] if e.get("doi") and not e["doi"].lower().startswith("10.48550/") else e.get("url", "")
        if url.startswith(("http://", "https://")):
            title = r"\href{" + tex(url) + "}{" + title + "}"
        fields = [title, r"\pubjournalstyle{" + tex(journal(e)) + "}"]
        volume = e.get("volume", "")
        if e.get("number"):
            volume += f"({e['number']})"
        pages = e.get("pages") or e.get("eid")
        if pages:
            volume += (": " if volume else "") + pages
        if volume:
            fields.append(tex(volume))
        if status != "published":
            fields.append("accepted" if status == "accepted" else "in press")
    else:
        fields = [title]
        if status == "submitted":
            fields.append("submitted")
    if status == "inpreparation":
        fields.append(r"{\em\bfseries in preparation}")
    elif y:
        fields.append(str(y))
    line = r"\item " + by + ", " + ", ".join(fields) + "."
    if arxiv(e) and status != "inpreparation":
        line += r" \href{https://arxiv.org/abs/" + arxiv(e) + r"}{\em arXiv:" + arxiv(e) + "}."
    if e.get("language", "").lower() == "chinese":
        line += " (in Chinese)"
    return line


def cv_data(items):
    lines = ["% Generated by update_bib.sh cv. Edit references.bib instead."]
    n = len(items)
    for is_article, heading in [(False, "Preprints"), (True, "Journal Articles")]:
        group = [e for e in items if article(e) == is_article]
        if not group:
            continue
        lines.append(r"\begin{cvpublicationsection}{" + heading + "}{" + str(n) + "}")
        if is_article:
            lines.append(r"\interlinepenalty=10000")
        for e in group:
            lines.extend(["%", cv_item(e)])
        lines.append(r"\end{cvpublicationsection}")
        n -= len(group)
    return "\n".join(lines) + "\n"


def build_cv(items):
    # Stage a complete build. A bad entry must not replace a working downloadable CV.
    source = cv_data(items)
    with tempfile.TemporaryDirectory(prefix="publications-") as folder:
        work = Path(folder)
        for p in CV.iterdir():
            if p.suffix in {".cls", ".tex", ".sty"} or p.name == "fonts":
                if p.name != "publication.tex":
                    (work / p.name).symlink_to(p)
        (work / "publication.tex").write_text(source, encoding="utf-8")
        for _ in range(2):
            result = subprocess.run(["xelatex", "-no-shell-escape", "-interaction=nonstopmode",
                                     "-halt-on-error", "CV_en.tex"], cwd=work,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            if result.returncode:
                raise ValueError("简历编译失败，原 PDF 已保留\n" + result.stdout.decode(errors="replace")[-1500:])
        pdf = (work / "CV_en.pdf").read_bytes()
    save(CV / "publication.tex", source)
    save(CV / "CV_en.pdf", pdf)
    save(ROOT / "assets/pdf/CV_en.pdf", pdf)
    print("已生成 CV_en/publication.tex、CV_en/CV_en.pdf 和 assets/pdf/CV_en.pdf")
