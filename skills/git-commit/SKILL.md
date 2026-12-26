---
name: git-commit
description: '用户要求 commit、提交或拟定消息时使用。递归检查子模块，确认后分仓备份、提交并校验 gitlink。'
---

# Git 提交

`$c` 为本技能 `scripts/commit.py` 的绝对路径（Python 3.12、Git）。每次在目标工作树运行，编号和 key 仅在本仓有效。

1. 各待提交仓根 `.gitignore` 须含 `/.agent-test/`，缺失先补再预览。规则无效、隔离路径已跟踪或为链接时停止。
2. `python -X utf8 "$c"` 预览本仓编号、XY、统计和递归子模块摘要。超过 30 项加 `--all`。逐仓审阅 `git diff --cached`、`git diff` 和新文件，检查异常增删、敏感内容并跑项目验证。
3. 按仓库与目的分组，列出基线、路径、验证结果和每笔完整消息。**用户确认后才暂存、提交**。只拟消息到此为止。各仓已有暂存全部归首组，部分暂存只提交索引版本，重命名选新旧两项。
4. 遵循项目规范，默认 `type(scope): 中文动词短语`，主题 ≤50 字，无句号。类型用 feat/fix/docs/style/refactor/test/chore/perf。正文空一行，多条用 `-`。

## 公开前的隐私检查

- 分开检查索引、工作区、新文件和本地待推送提交（含消息与作者、提交者邮箱）。上游未配置时先确认比较基线。只报告文件、行号和风险类型；邮箱可报告是否匿名，不回显原值。
- 检查隐藏文件、示例、日志和附件。凭据由密钥管理器注入，主机、账号、目录等从宿主或仓库外配置取得。发现疑似泄露先停，核实并移出；已暴露的凭据应撤销或轮换。工作树清理不能消除历史，改写历史需另行授权。

## 子模块

- `sub` 对比父仓 HEAD（base）、索引（index）与子仓 HEAD。staged/work/new 为子仓暂存、未暂存、未跟踪文件数。进入有变更的子仓重复预览。遇未初始化、冲突或游离 HEAD 上的改动，先报告并确认处理方式，不自动检出或切分支。
- 单列已有指针偏移，核对 `git diff --submodule=log --ignore-submodules=none` 和暂存差异。明确确认是否更新指针及目标版本。未授权不推送，未确认子提交远端可达时提示风险。
- 从最深子仓逐层提交并验签。每层完成后重新预览父仓，按路径重新匹配编号。只允许已确认的指针变化，意外变化停下重审。子仓干净且 HEAD 与批准目标或本次新提交一致后，父仓只选 gitlink 编号，每个指针附 `--link 编号=完整提交号`。仅指针变化无需在子仓建空提交。

## 执行

每组逗号连接，组间空格。消息用独占一行的 `---` 分隔。PowerShell 7 示例中 `$oid` 是已核对的子仓完整提交号。

```powershell
'fix(parser): 保留空字段' | python -X utf8 "$c" --apply KEY 1,2
'chore(deps): 更新解析器指针' | python -X utf8 "$c" --link "3=$oid" --apply NEW_KEY 3
```

每仓在 `.agent-test/git-commit/commit-<随机值>/` 备份并验证补丁、工作区和未跟踪文件，父仓单独记录指针。用 UTF-8 无 BOM、LF 消息文件执行 `git commit -F`。逐笔核对树、父提交及指针，有签名即验，要求签名时缺失即停。本仓整批成功才清理。最后复查各仓，报告提交、指针和剩余改动。

失败即停，报告已生成提交与保留的备份路径，核查后重新确认剩余范围，禁止重放整批、绕过 hook/签名或强制重置。签名失败走 `gpg-sign`，换行报错走 `lf-to-crlf`。恢复先在 `manifest.json` 所记基线副本上用 `git apply --cached` 应用非空 `index.patch`，按 `work/` 取回文件，空哈希表示删除。按 `gitlinks` 分仓核对指针，覆盖前征得同意。

## 失败处理（稳定错误文本）

- `groups require --apply`：预览时传了分组或 `--link`，移除这些参数后重新预览。
- `stale review or missing groups, scan again`：预览编号失效，重新预览。
- `review changed before staging, scan again`：工作区在确认后变化，重新预览确认。
- `index scope mismatch` / `HEAD or file list changed`：范围或基线变化，重新核对。
- `changed during staging: <n>`：暂存期间文件变动，按路径重审。
- `Git operation in progress`：先结束其他 Git 操作。
- `detached submodule HEAD: confirm a branch before committing`
- `commit tree or parent differs, inspect HEAD`
- `submodule changed after commit, inspect HEAD and gitlinks`
- `unexpected changes after commit, inspect HEAD and status`
- `gitlink target or staged pointer differs: <name>`
- `uninitialized or dirty submodule: <name>; finish child first`
- `missing index patch` / `backup mismatch: <name>`

签名失败走 `gpg-sign`，换行报错走 `lf-to-crlf`。任一错误即停，报告已生成提交与备份路径，核查后只重新确认剩余范围，禁止重放整批。

## 验证

- 逐笔核对提交树、父提交与 gitlink 指针；有签名即验，要求签名时缺失即停。
- 本仓整批成功后才清理备份；最后逐仓复查 `git status`，报告提交、指针与剩余改动。

## 脚本

本技能使用 `scripts/commit.py`（Python 3.12，Git），无其他辅助脚本。
