"""Command line for the publications workflow. Requires Python >= 3.9."""
import argparse
import sys

from abstracts import audit
from library import LIBRARY, WEB, entries, papers, patch, save
from render import article, authors, ordered, web_data, web_text, build_cv


def website_entries():
    if not WEB.is_file():
        return {}
    return entries(WEB.read_text(encoding="utf-8"), personal=False)


def record_verifications(items, website, verified, changes):
    """Never mark an unpublished, unverified or out-of-sync web abstract as checked."""
    count = 0
    for e in items:
        mark = verified.get(e.key)
        if mark and website.get(e.key, {}).get("abstract") != web_text(e["abstract"]):
            mark = None
        if e.get("abstractverified") != mark:
            changes.setdefault(e.key, {})["abstractverified"] = mark
            count += 1
    return count


def main():
    parser = argparse.ArgumentParser(description="从 JabRef 主库同步个人主页和英文简历。")
    parser.add_argument("action", nargs="?", choices=["check", "abstracts", "web", "cv", "all"],
                        default="all", help="只读核对 / 更新摘要 / 生成主页数据 / 编译并同步简历 / 全部（默认）")
    parser.add_argument("--diff", action="store_true", help="仅显示 2025 年起已发表论文的 arXiv 与正式版摘要差异")
    args = parser.parse_args()
    action = args.action
    text = LIBRARY.read_bytes().decode("utf-8")
    records = entries(text)
    items = ordered(papers(records))
    for e in items:
        authors(e)
    print(f"个人分组 {len(records)} 条，展示 {len(items)} 篇，期刊 {sum(map(article, items))} 篇")
    if action in {"check", "abstracts", "all"}:
        verified = {}
        changes, notices = audit(items, detail=args.diff, website=website_entries(), verified=verified)
        if action == "check":
            print("只读检查完成，未写入文件")
            return
        changed_count = len(changes)
        if changes:
            items = ordered(papers(entries(patch(text, records, changes))))
        if LIBRARY.read_bytes() != text.encode():
            raise ValueError("主库在运行期间被修改，请重新运行")
        if notices:
            print("可用 check --diff 查看 arXiv 与正式版的摘要差异。")
    if action in {"web", "all"}:
        save(WEB, web_data(items))
        print("已生成 _bibliography/my_publications.bib")
    if action in {"abstracts", "all"}:
        marked_count = record_verifications(items, website_entries(), verified, changes)
        if changes:
            save(LIBRARY, patch(text, records, changes), original=text)
            print(f"主库已更新 {changed_count} 篇摘要、{marked_count} 个核验标记")
    if action in {"cv", "all"}:
        build_cv(items)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, OSError) as exc:
        sys.exit(f"同步失败：{exc}")
