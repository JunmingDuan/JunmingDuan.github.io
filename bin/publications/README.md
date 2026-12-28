# 个人论文同步

在 `homepage` 目录运行。日常只需在 JabRef 中编辑上一级的 `references.bib`，保存后再同步。旧的 `../my_publications.bib` 仅作历史存档。

日常更新只需两条命令。先运行第一条，检查论文列表和简历 PDF，确认后再运行第二条。

```bash
./update_bib.sh
./publish.sh
```

| 命令 | 作用 |
| --- | --- |
| `./update_bib.sh` | 核对并补全摘要，再生成主页论文数据、编译和同步英文简历 |
| `./update_bib.sh check` | 只读核对论文、主稿、arXiv 和期刊正式版 |
| `./update_bib.sh check --diff` | 展开 arXiv 与正式版的摘要差异，∅ 表示该侧没有对应文字 |
| `./update_bib.sh abstracts` | 只更新主库摘要和核验标记，使用已有的主页数据做对照 |
| `./update_bib.sh web` | 离线生成 Jekyll 读取的 `_bibliography/my_publications.bib` |
| `./update_bib.sh cv` | 离线生成 `CV_en/publication.tex`，编译 `CV_en/CV_en.pdf`，同步到 `assets/pdf/CV_en.pdf` |
| `./publish.sh --dry-run` | 预览两个仓库待发布的文件和本地待推送提交数，不联网、不提交 |
| `./publish.sh` | 提交并推送英文简历和主页到各自的 `origin/main` |

`update_bib.sh` 只在本地生成文件。两个脚本都不会更改论文源稿或向 arXiv 投稿。请直接编辑简历的其他章节，论文部分和主页的 BibTeX 文件在同步时会重新生成。

## 日常操作

1. **新增论文**　在 JabRef 中将条目加入 `My publications` 分组，可以同时属于其他组。期刊文章、预印本和准备中的论文共用这份列表。学位论文不在其中展示。移出分组后，两处列表都会在下次生成时移除该条目。
2. **投稿**　有 arXiv 编号时用 `arxiv` 或 `eprint` 记录，已有的 arXiv DOI 也能识别。已投稿设 `pubstate = {submitted}`，仅英文简历显示 submitted。普通预印本可用 `preprint`，准备中用 `inpreparation`。准备中的论文不公开摘要。可用 `arxivdate = {YYYY-MM}` 指定预印本展示年月。
3. **发表**　在原条目中填写期刊、年份、卷页和正式 DOI，保留 arXiv 编号。将 `pubstate` 改为 `published`，或对信息完整的 `@Article` 删除旧状态。通过 JabRef 的 `file` 关联正式出版的 PDF。已接收及待刊还可分别用 `accepted` 和 `inpress`。
4. **更新**　保存主库。需要先预览时运行 `./update_bib.sh check --diff`，随后运行 `./update_bib.sh`。如脚本写入了主库，在 JabRef 中重新载入磁盘版本，避免用陈旧内容覆盖它。
5. **发布**　检查生成结果后执行 `./publish.sh`。主页推送会触发 [GitHub Actions 部署](https://github.com/JunmingDuan/JunmingDuan.github.io/actions/workflows/deploy.yml)，脚本完成后可在这里查看部署结果。

### 发布范围与重试

- 简历仓库只提交 `publication.tex`、`CV_en.pdf`。主页仓库日常只提交 `_bibliography/my_publications.bib`、`assets/pdf/CV_en.pdf`。其他文件即使已暂存也不会一起提交。
- 首次发布会额外提交 `update_bib.sh`、`publish.sh`、论文同步程序及说明、`_config.yml` 和 `_layouts/bib.liquid`。后续对这些文件的编辑需单独提交。
- 两份简历 PDF 需要一致。正式发布时先检查两个仓库的 `main` 分支和远端状态。远端有新提交或存在涉及其他文件的待推送提交时，脚本会停止，保留本地修改。
- 两个仓库先各自提交变更，然后推送简历，最后推送主页。没有变更时跳过。如果一个仓库推送失败，已成功的推送会保留。解决网络、认证或分支问题后可直接重跑 `./publish.sh`，已有提交会继续推送。

### 姓名和通讯作者

按姓名识别本人，如 `Duan, Jun Ming`、`Junming Duan`、`DUAN Junming`。分组决定收录，`author+an` 中的 `me` 不参与筛选。若原作者只有缩写或需更正展示姓名，可将完整的 BibTeX 作者列表写入 `displayauthor`，保留原始 `author`。无法唯一识别本人时脚本会提示检查。

本人是通讯作者时填 `corresponding = {true}`。如需给指定作者标星，可按作者顺序填从 1 开始的序号，如 `corresponding = {1 3}`。两处均会标星。

### 摘要及提醒

- **正式版 PDF 来源**　从 JabRef 条目的 `file` 字段定位本地期刊 PDF，排除单列的补充材料。相对路径从 `references.bib` 所在目录解析。脚本不会从出版社下载 PDF。
- **首次核验**　运行 `./update_bib.sh` 时，脚本核对正式版摘要、主库的 `abstract` 和 Jekyll 读取的 `_bibliography/my_publications.bib`。一致后在主库写入 `abstractverified`，不向网页导出这个字段。`abstracts` 只在现有网页数据已经一致时记录核验结果。`check` 为只读，单独运行不会写标记。
- **后续运行**　有效标记允许跳过 PDF 文本提取，用已核实的主库摘要继续比对 arXiv。`pdf-v1-` 代表程序核验，`manual-v1-` 代表人工核验。主库摘要、网页摘要、出版信息或主附件路径、大小、修改时间变化时，原标记失效。脚本不会自动认证无法提取的扫描件。
- **强制重新核验**　在 JabRef 删除该篇的 `abstractverified` 字段并保存，再运行 `./update_bib.sh`。只需重新核验这一篇。核验比较的是本地主页数据，线上展示仍取决于 Git 发布。
- 有 arXiv 编号的论文按不含版本后缀的编号批量查询最新公开版本。仅向 arXiv 发送编号，不上传主库、PDF 或 TeX 文件。
- 本地从 `../Research/Papers/<年份>/<项目>/Doc/` 搜索期刊主稿，根据题名和作者匹配。找不到唯一主稿时，在条目中指定相对路径，如 `texfile = {2026/Project/Doc/main.tex}`。支持常见的 abstract 环境和摘要命令，不执行 TeX 宏。
- **只提醒 2025 年及以后正式发表的论文中，arXiv 与期刊正式版摘要有内容差异的条目。** 以发表年份为准。预印本、已录用未发表的稿件、主稿或主库差异均不触发提醒。汇总显示实际完成比对的篇数和符合年份条件且有 arXiv 编号的发表篇数。
- 比较时忽略普通标点、空白、英文复合词连字符和常见等价的 LaTeX 排版。保留数字、否定词和公式中的运算符、上下标及分组。按文字规则比对，近义改写仍可能显示为差异。归一化后的文字仅用于比较。
- **已发表论文优先使用核实过的正式版。** 脚本比对附件首页的 DOI、卷号、作者和出版标记。arXiv 或主稿与正式版不同时仍更新主库。扫描件、不支持的版式或附件不确定时请人工核对正式版并填入 `abstract`。
- 每篇论文只维护一个 `abstract`，主页直接使用此字段。暂无正式版时，arXiv 与本地主稿一致才会自动更新摘要。两者有差异时，已核定的 `abstract` 保持不变。
- 无 arXiv 编号的已发表论文，缺少正式版附件且 `abstract` 为空时从唯一匹配的主稿补全。无法核实时跳过相应比对，其他论文继续处理。
- 主库写入前在 `../publication-backups/` 下创建带时间戳的备份。只修改个人条目的目标字段。运行期间发现主库另有改动时停止写入。简历在临时目录编译成功后才替换原文件。

## 环境

使用 Python 3.9 或更新版本的标准库。联网核对使用 curl，期刊 PDF 提取使用 Poppler 的 pdftotext，简历使用已有的 XeLaTeX、宏包及系统字体。离线自测命令为 `python3 -B -m unittest discover -s bin/publications`。
