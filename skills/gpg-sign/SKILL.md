---
name: gpg-sign
description: 处理 Git 签名或验签失败，包括原生 GnuPG、keyboxd 和受限环境问题。
---

# Git 签名排障

适用于签名或验签失败、提交缺签、`error opening key DB`、受限环境无法签名时。先核对原提交范围、HEAD 和暂存区，保留原备份。禁止关闭签名、跳过 hook 或自动重写历史。
1. 用 git status --short、git rev-parse --verify HEAD 判断提交是否已存在，首次提交允许无 HEAD。已存在则只验签，不重复提交。
2. 核对 git config --show-origin --get commit.gpgsign、gpg.format、gpg.program、user.signingkey。只报告配置是否存在和来源层级，隐藏个人路径、邮箱、签名标识与指纹。缺省签名键不代表无需签名。按签名格式选工具。
3. 对 OpenPGP 用 Get-Command gpg -All 确认路径。区分 MSYS 管道、原生 GnuPG 的 keyboxd 访问、密钥缺失和交互口令提示。agent 在线不足以证明签名成功。不要记录密钥或口令。
4. 若受限会话不能访问签名服务，遵循当前权限策略，必要时转交普通终端。没有生成提交且范围仍经授权时，回到 git-commit 重新预览与核实，仅对剩余范围使用 git commit -F。
5. 对具体提交执行 git verify-commit <oid>，仅退出码 0 表示通过。无法验证要单独说明。已生成但缺签的提交先确认是否已发布，任何历史改写另行征得同意。

## 失败分类

- 无提交：`git rev-parse --verify HEAD` 失败且无提交记录 → 先提交。
- 密钥缺失：签名报 `No secret key` → 报告缺失，不伪造签名。
- 格式/程序错：`gpg.format` 与 `gpg.program` 不匹配 → 按格式选工具并报告不匹配项。
- 口令交互：签名等待输入 → 转普通终端处理，不记录口令。
- keyboxd 失败：`error opening key DB`、`sending fd to keyboxd: Input/output error` → 受限沙箱连不上 Medium keyboxd，到非沙箱重试。
- `gpg-connect-agent "KEYINFO --list" /bye` 返回 keygrip 只说明 agent 活着，不代表能签。
- 验证：`git verify-commit <oid>` 退出码 0 才通过，其他情况单独说明。

## 备份与回滚

签名失败未生成提交时无需回滚；已生成提交缺签且未发布时，需另行征得同意后 amend 或重做。禁止关闭签名、跳过 hook、改写历史。无生成提交且范围仍获授权时，回到 `git-commit` 重新预览，仅对剩余范围提交。

## 脚本

无专用脚本；以上 Git/GPG 命令即接口。
