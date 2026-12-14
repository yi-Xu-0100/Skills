---
name: git-commit
description: '用户要求 commit、提交代码或拟定提交信息时使用。按变更分组，确认后备份并提交。'
---

# Git 提交

在目标仓库运行。`$c` 指向本技能目录下的 `scripts/commit.py` 绝对路径（Python 3.12，Git）。

1. `python -X utf8 "$c"` 预览分支、key、编号、XY 状态和两层统计。无改动即停。超过 30 项用 `--all`。按范围看 `git diff --cached`、`git diff` 和新文件内容，检查异常增删、敏感信息，运行项目验证。
2. 按目的分组，展示范围、验证结果和每笔完整消息，**用户确认后才暂存和提交**。只拟消息则止于此。已有暂存必须全部属于首组，部分暂存只提交索引版本。重命名需同时选删除和新增。遇意外改动先问。
3. 按项目规范，默认 `type(scope): 中文动词短语`，主题 ≤50 字，不加句号。类型用 feat/fix/docs/style/refactor/test/chore/perf。正文空一行，多条用 `-`。
4. 用预览 key 和编号执行。每组用逗号连接，组间空格，消息按组用独占一行的 `---` 分隔。PowerShell 7 示例（单笔只留一组和一条消息）：

```powershell
@'
fix(parser): 保留空字段
---
test(parser): 覆盖连续分隔符
'@ | python -X utf8 "$c" --apply KEY 1,2 3
```

脚本核对快照，在 Git 元数据目录备份并验证暂存补丁、工作区及未跟踪文件，再逐组 `git commit -F`（UTF-8 无 BOM、LF）。全部通过才清理。成功只报短哈希、范围和剩余数。

失败即停，报告已成功的提交和备份路径。先查 HEAD、索引和工作区，重新预览并确认剩余范围，勿重放整批。签名失败走 `gpg-sign`，多笔合并授权。换行报错走 `lf-to-crlf`。禁止绕过 hook、签名或强制重置。

恢复先检查 `manifest.json`，在记录的基线副本（首次提交用空仓库）用 `git apply --cached` 应用非空 `index.patch`，按 `work/` 原路径取回文件，清单中空哈希表示删除。覆盖前征得同意。
