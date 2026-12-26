---
name: dsh-skill-install
description: 安装、更新或排查 DSH 本地 Skill 时使用。核实来源、调用策略、重名与 Magpie 管理状态。
---

# DSH 技能维护

适用于安装、更新、删除或排查 DSH 本地技能；同名冲突、auto/manual/hidden 策略判断、Magpie Junction 归属或运行时未生效时使用。

先确认目标宿主和范围。审查只跑只读命令。更新前检查真实路径、其他宿主共享情况和用户已有修改。

```powershell
# $skillDir 是宿主报告的本技能目录绝对路径
$s = Join-Path $skillDir scripts/dsh_skill.py
python -B -X utf8 $s roots
python -B -X utf8 $s audit
python -B -X utf8 $s inspect git-commit
python -B -X utf8 $s validate git-commit
```

使用 Python 3.12+ 和 DSH 进程提供的 DSH_NODE_EXECUTABLE、DSH_INSTALL_DIR 解析 YAML。缺少运行环境时回到 DSH 内验证，不能把解析失败当通过。
`doctor` 等同 `audit`。`list --all` 额外列出 Claude 目录供比对。auto 表示允许模型调用，manual 表示允许用户调用，hidden 表示两者都关闭。
脚本只列文件系统候选。默认项目根是最近有 .git 的祖先，否则为当前目录。目录入口和一级 .md 均可发现。目录与声明名一致是本工具的安装约定。
先比较作用域，再比较 rank 和注册顺序。项目 DSH/agents 为 100/200，运行时注册 250、自定义 300、用户 DSH/agents 400/500、配置的内置目录 600。额外来源需核实当前 preset 与插件。

如 Magpie 使用自定义技能根，由宿主设置 `SKILLS_MAGPIE_ROOT` 为该 `skills` 目录的绝对路径，默认受管目录仍受保护。`roots`、`audit`、`inspect` 的输出仅供本地核查，对外只报告根别名、策略和冲突类型。

## 安装与更新

1. 确认用户指定的来源、目标根及附带文件。共享技能走 Magpie Library 源目录，禁止删除再重建联接。备份并验证可还原后才更新源文件。
2. 常规目录先审阅来源及脚本。本地安装会复制 Git 忽略的文件，先检查隐藏文件、示例和脚本内容，私有配置放在技能目录外。优先使用已审阅的本地快照。远程认证用 Git 凭据管理器或 SSH agent；仅用不含查询、片段和认证信息的地址（SSH 可用 `git@`），私有仓库可先用已配置的 Git 客户端检出并审阅。Git URL 的 dry-run 不下载也不验证远端内容。
3. 对已确认的独立技能目录执行下列预演，确认范围后去掉 --dry-run。只有更新已授权时才加 --force。

```powershell
python -B -X utf8 $s install $source --name $name --root user-dsh --dry-run
```

支持 project-dsh、project-agents、user-dsh、user-agents 和绝对路径。默认不保留 .git。源中有链接时停止。校验失败不得覆盖。
更新先在同卷暂存并校验，再将旧目录移入 .previous-*，发布后核验哈希。失败时检查实际路径及备份，目录发生冲突时禁止盲目覆盖。
4. 用 audit 和 inspect 复核。模型可调用项再核对会话工具实际加载的 provider、路径和正文。仅手动项检查用户命令列表。不可仅凭磁盘清单判定运行时。

## 失败处理

停止条件：来源未审阅、源中含链接、目标重名、frontmatter 校验失败、目标为链接或 Magpie 管理路径、或可能覆盖 Junction。

`dsh_skill.py` 的稳定错误文本：

- `linked target: update the managed source instead`
- `use Magpie Library to update managed skills`
- `existing target requires --force and a skill entry`
- `flat skill with same name exists`
- `source and destination overlap`
- `invalid skill name`
- `use a clean Git URL without credentials, query or fragment` / `invalid Git SSH source`：改用干净地址。
- `private file in skill package; move it outside the source`：移出私有文件，不自动删除。
- `SKILLS_MAGPIE_ROOT must be absolute`：核实受管根。
- `use an absolute, unlinked root or a known alias`
- `destination changed during staging`
- `backup mismatch`
- `installed bytes differ`
- `copy mismatch`
- `linked or missing directory`
- `nested links not supported`

`check_skill` 报错：frontmatter 缺 `name`/`description`、name 非 kebab-case 或与目录名不一致、缺 frontmatter、`invalid YAML or DSH parser unavailable`、`need DSH_NODE_EXECUTABLE and DSH_INSTALL_DIR for YAML validation`、`invalid disable-model-invocation/user-invocable`。`--force` 只在逐项授权后使用；缺少 YAML 运行环境不等于校验通过。

## 备份与回滚

更新前记录源路径、Junction 目标、mtime 与 SHA-256，按相对路径备份到 Git 元数据下的独立目录并验证可还原。发布失败时保留旧目录或 `.previous-*` 暂存，按实际路径恢复后重跑 `audit`、`inspect`、`validate`。禁止从生效副本反向覆盖 Magpie 源，禁止删除再重建 Junction。

## 验证

```powershell
python -B -X utf8 $s audit
python -B -X utf8 $s inspect $name
python -B -X utf8 $s validate $name
```

退出码 0 才算通过。模型可调用项再核对当前会话实际加载的 provider、路径与正文；仅手动项检查用户命令列表。不能只凭磁盘清单判定运行时生效。

## 脚本

本技能使用 `scripts/dsh_skill.py`（Python 3.12+，Git），无其他辅助脚本。
