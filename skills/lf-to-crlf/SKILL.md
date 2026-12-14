---
name: lf-to-crlf
description: 'Git 报 LF would be replaced by CRLF 或用户要求将变更文件转为 CRLF 时使用。'
---

# LF → CRLF

在目标仓库运行。`$e` 指向本技能目录下的 `scripts/eol.py` 绝对路径（Python 3.12，Git）。

1. `python -X utf8 "$e" -- "相对仓库根目录的路径"` 只预览报错文件，可传多条。批量处理才省略路径，范围为已暂存、未暂存和未忽略的新文件。反向报错 `CRLF would be replaced by LF` 不适用。
2. 核对 `convert`、跳过原因和 key。批量默认列前 20 个目标，`--all` 展开。优先遵循 `.gitattributes`，再看 Git 配置。仅用户明确要求且项目允许时加 `--manual` 放宽未指定 eol 的限制。`eol=lf`、二进制、链接、非 UTF-8、特殊过滤和孤立 CR 均跳过。
3. 确认范围后，原参数在 `--` 前加 `--write KEY`。脚本先备份至 Git 元数据目录，按字节转换裸 LF 并回读，保留 BOM、原有 CRLF 和末尾状态。只改工作区。
4. 报转换数、跳过原因和备份位置。失败或 key 失效时重新预览，必要时从备份按原路径恢复。成功后仅重试已获准的操作，提交须更新预览。不要用 `git add -n` 验证 safecrlf，也不要关闭检查。
