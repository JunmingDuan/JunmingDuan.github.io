#!/bin/bash
# Run after ./update_bib.sh. Compatible with macOS Bash 3.2.
set -euo pipefail
cd "$(dirname "$0")"

stop_publish() {
    printf '发布已停止。%s\n' "$*" >&2
    exit 1
}

preview=0
case "$*" in
    "") ;;
    --dry-run) preview=1; export GIT_OPTIONAL_LOCKS=0 ;;
    -h|--help)
        echo './publish.sh [--dry-run]  提交并推送英文简历和主页。--dry-run 仅在本地预览。'
        exit 0 ;;
    *) stop_publish '用法为 ./publish.sh [--dry-run]' ;;
esac

cv_files=(publication.tex CV_en.pdf)
site_files=(_bibliography/my_publications.bib assets/pdf/CV_en.pdf)
setup_files=(publish.sh update_bib.sh _config.yml _layouts/bib.liquid
    bin/publications/{README.md,abstracts.py,journal.py,library.py,render.py,sync.py,test_publications.py})

check_repository() {
    local repo=$1
    [[ -e "$repo/.git" ]] || stop_publish "$repo 缺少独立 Git 仓库。"
    [[ "$(git -C "$repo" symbolic-ref --quiet --short HEAD)" == main ]] ||
        stop_publish "$repo 当前分支应为 main。"
    [[ "$(git -C "$repo" rev-parse --abbrev-ref '@{upstream}')" == origin/main ]] ||
        stop_publish "$repo 的上游应为 origin/main。"
    [[ -z "$(git -C "$repo" ls-files -u)" ]] || stop_publish "$repo 存在未解决的冲突。"
    if (( !preview )); then
        git -C "$repo" fetch --quiet --no-tags origin refs/heads/main:refs/remotes/origin/main
    fi
    git -C "$repo" merge-base --is-ancestor origin/main HEAD ||
        stop_publish "$repo 的远端有新提交，请先同步后再发布。"
}

review_files() {
    local repo=$1 label=$2 file outside pending
    shift 2
    local excludes=()
    for file in "$@"; do
        [[ -f "$repo/$file" && -s "$repo/$file" && ! -L "$repo/$file" ]] ||
            stop_publish "$repo/$file 缺失、为空或是符号链接。请先检查生成结果。"
        excludes+=(":(exclude)$file")
    done
    # A push sends all commits ahead of the remote, even with a path-limited commit.
    outside=$(git -C "$repo" log -m -1 --oneline origin/main..HEAD -- . "${excludes[@]}")
    [[ -z "$outside" ]] || stop_publish "$label 有涉及其他文件的未推送提交，请先单独处理。$outside"
    pending=$(git -C "$repo" rev-list --count origin/main..HEAD)
    printf '\n%s → origin/main（已有 %s 个待推送提交）\n' "$label" "$pending"
    git -C "$repo" status --short --untracked-files=all -- "$@"
}

commit_files() {
    local repo=$1 message=$2
    shift 2
    git -C "$repo" add -- "$@"
    if ! git -C "$repo" diff --cached --quiet -- "$@"; then
        git -C "$repo" commit --only -m "$message" -- "$@"
    fi
}

push_repository() {
    local repo=$1 label=$2
    if [[ "$(git -C "$repo" rev-parse HEAD)" == "$(git -C "$repo" rev-parse origin/main)" ]]; then
        echo "$label 已同步，跳过推送。"
    else
        git -C "$repo" push origin HEAD:refs/heads/main ||
            stop_publish "$label 推送失败，本地提交已保留。解决问题后重新运行 ./publish.sh。"
    fi
}

cmp -s CV_en/CV_en.pdf assets/pdf/CV_en.pdf ||
    stop_publish '两个简历 PDF 不一致或缺失，请先运行 ./update_bib.sh。'
check_repository CV_en
check_repository .
if ! git cat-file -e origin/main:publish.sh 2>/dev/null; then
    echo '首次发布将包含论文同步脚本、配置和模板。'
    site_files+=("${setup_files[@]}")
fi
review_files CV_en 英文简历 "${cv_files[@]}"
review_files . 个人主页 "${site_files[@]}"
if (( preview )); then
    echo '仅本地预览，未联网、提交或推送。'
    exit 0
fi

# Prepare both commits before pushing. Push the site last to trigger deployment.
commit_files CV_en 'Update publications and CV' "${cv_files[@]}"
commit_files . 'Update publications and downloadable CV' "${site_files[@]}"
push_repository CV_en 英文简历
push_repository . 个人主页
echo '两个仓库均已同步。'
