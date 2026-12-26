# Personal Skills

个人技能（skill）集合。每个技能是一组可复用的任务指令，让 Claude / DSH 按既定方式完成某类专门、可重复的工作。

> Agent 入口见 [`AGENTS.md`](AGENTS.md)；本文件承载仓库的详细说明。

## 目录结构

```text
skills/
├── <skill-name>/
│   └── SKILL.md       # 指令 + YAML frontmatter（name、description）
└── ...
template/
└── SKILL.md            # 新 skill 模板
```

技能目录内可按需放置：

- `scripts/` — 可执行脚本
- `references/` — 参考文档
- `assets/` — 其它资源

## 文档存放约定

- 公开使用说明写在仓库 `README.md` 或对应技能的 `SKILL.md` 中。随技能发布的详细资料放在 `skills/<skill-name>/references/` 或 `skills/<skill-name>/docs/`。
- 内部实施方案、审计报告和设计草稿放在仓库根目录 `docs/`，仅在本地保留。Git 规则 `/docs/` 只匹配根目录，不影响技能内的同名目录。
- 公共技能应能独立使用，不依赖本地文档。密钥和私有配置仍放在仓库外。

## 使用方式

当某个技能的 `description` 与当前任务匹配时，宿主（Claude / DSH）会加载它。每个技能位于 `skills/` 下自己的目录中，核心是 `SKILL.md`：YAML frontmatter 声明 `name`、`description`，其后是 Markdown 指令。

## 新增技能

1. 在 `skills/<your-skill-name>/` 下新建目录（名称用 kebab-case）
2. 以 `template/SKILL.md` 为起点
3. 填写 `name` 与 `description`
4. 在 frontmatter 之后编写技能指令
5. 按需添加 `scripts/`、`references/`、`assets/` 子目录

## 约定

- 技能名使用 kebab-case，如 `lf-to-crlf`
- `description` 是主要触发机制：既要说明技能做什么，也要说明什么时候应触发
- 描述语言随目标工作流：面向中文工作流用中文，其余用英文
- 指令采用渐进披露结构（先摘要，后细节）
- 需要可执行脚本时放在技能目录的 `scripts/`，配套文档按上面的存放约定归类
- 仓库文件一律 **UTF-8 无 BOM + LF**（`core.autocrlf=false`、`core.safecrlf=true`）

## 公共技能的配置边界

技能包只保存流程、参数名和无真实数据的示例。复制整个目录也可能带走 Git 忽略的文件，私有配置应放在**仓库和技能目录之外**。

| 数据 | 如何引入 | 缺失时 |
|---|---|---|
| 工作区、工具路径 | Git 仓库根、宿主返回的技能目录、已核准版本的 PATH | 停止并说明缺少的工具或目录 |
| 部署地址、实例名、维护标记 | 操作员核实目标后，由启动器从仓库外的本地配置注入当前进程 | 不猜地址、不启动服务 |
| 密钥、令牌、签名口令 | 由宿主密钥库、Git 凭据管理器或签名代理交给实际使用它的进程 | 只报告缺少的授权，不索取明文 |

例如，PowerShell 启动器可在运行健康检查的同一进程中设置 `$env:OV_HEALTH_URL = $verifiedHealthUrl`。`$verifiedHealthUrl` 是已核实、无认证信息的完整地址。按部署选用 `OV_MAINTENANCE_FILE`、`OV_WSL_DISTRO` 和 `OV_CONTAINER`，详见 [OpenViking 恢复](skills/openviking-recovery/SKILL.md)。不同终端或独立进程不共享临时赋值；由宿主启动子进程时传入需要的字段。

公开前分别审阅本地提交、索引、工作区和新文件。检查示例、附件、日志与 Git 作者和提交者邮箱；需要匿名时先在本地配置托管平台提供的隐私邮箱。只报告风险类别和位置，不粘贴密钥、配置全文或原始日志。忽略规则不影响已跟踪文件和提交历史。

## 现有技能

| 技能 | 说明 |
|---|---|
| [`dotnet-format-sandbox`](skills/dotnet-format-sandbox/SKILL.md) | 按项目约定格式化 .NET 和 XAML，在隔离副本验证构建 |
| [`dsh-skill-install`](skills/dsh-skill-install/SKILL.md) | 检查 DSH 技能来源、调用策略与安装包，预演本地安装 |
| [`git-commit`](skills/git-commit/SKILL.md) | 审阅变更和子模块，确认后备份、分组提交并校验 |
| [`gpg-sign`](skills/gpg-sign/SKILL.md) | 诊断 Git 签名与验签失败 |
| [`humanizer-zh`](skills/humanizer-zh/SKILL.md) | 润色中文文本并保留原意和受保护结构 |
| [`lf-to-crlf`](skills/lf-to-crlf/SKILL.md) | 按 Git 属性预览和转换换行符 |
| [`mineru`](skills/mineru/SKILL.md) | 通过 MinerU 云端 MCP 解析获准上传的文档 |
| [`openviking-recovery`](skills/openviking-recovery/SKILL.md) | 检查 OpenViking 服务、检索与恢复条件 |
| [`ov-experience-memory`](skills/ov-experience-memory/SKILL.md) | 按任务查找并核实 OpenViking 经验 |
| [`wpf-offscreen-render`](skills/wpf-offscreen-render/SKILL.md) | 离屏渲染 WPF 界面并核对布局 |

## Git 规范

> 备份改动、`git commit -F`、签名验证等可执行细节见 [`skills/git-commit/SKILL.md`](skills/git-commit/SKILL.md)；本节只写仓库级约定。

### 安全策略

- **可直接执行**（无需确认）：`git status`、`git diff`、`git log`、`git branch`、`git show`、`git stash`
- **需确认**：`git add`（涉及大量文件时尤其要确认）、`git commit`（执行前必须征得同意）、`git checkout`（切换分支或恢复文件）
- **严格禁止**（除非用户明确书面批准）：`git push`、`git merge`、`git rebase`、`git reset --hard`、`git clean -f`、`git checkout -- <file>`、`git branch -D`

安全原则：

- 发现非本人造成的意外变更时**立即停止**当前操作并告知用户，不得擅自处理
- **永不**使用 `--no-verify`、`--no-gpg-sign` 等绕过 hook 的参数
- **永不**对 `main`/`master` 执行 force push
- **不** amend commit（用户明确要求除外）；提交失败时创建新提交而非 amend

### 提交信息格式

```text
<type>(<scope>): <subject>

<body>
```

- 语言用中文；一次提交只做一件事，不同问题拆成多个小而聚焦的提交
- `type` 取值：`feat` `fix` `docs` `style` `refactor` `test` `chore` `perf`
- `subject` 最多 50 字符，命令语气（「添加」而非「添加了」），不加句号，说清动机而非罗列改动
- `body` 可选；复杂提交用 `-` 分条说明「做了什么」「为什么」，并补充前置条件、影响范围、回滚方式

示例：

```text
feat(lf-to-crlf): 新增 Git 报错场景的自动触发

当 git add/commit 遇到 "fatal: LF would be replaced by CRLF" 报错时，
自动提取文件路径并完成转换，无需手动扫描整个仓库。
```

```text
fix(scripts): 修复 perl 在 PowerShell 下的路径转义问题
```

### 提交流程

1. 运行 `git status`、`git diff`，确认所有待提交改动
2. 按上述规范编写提交信息，展示给用户确认
3. 用户同意后执行提交（走 `git-commit` skill）
4. 变更存在时，提交前运行项目的 lint / 验证命令
