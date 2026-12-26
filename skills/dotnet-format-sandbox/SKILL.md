---
name: dotnet-format-sandbox
description: 在 Windows 上使用 CSharpier 和 XAML Styler 格式化 .NET 项目，处理受限环境的工具还原问题。
---

# 按仓库规则格式化

1. 先读仓库 AGENTS.md、.editorconfig、.gitattributes、工具清单与 XAML Styler 配置。按仓库约定保留编码和换行，不统一改成 CRLF。
2. 在仓库根运行 `git status --porcelain=v1 -z --no-renames -uall`，按 NUL 分隔读取路径。合并已暂存、未暂存和未跟踪文件，过滤删除项、冲突、链接及生成目录，只保留本次授权的现存 .cs 和 .xaml 文件。部分暂存时先核对索引和工作区，不自动暂存。
3. 备份选中文件到 Git 元数据目录下独立目录，按相对路径复制并校验哈希。先预览差异，保留其他改动。
4. 用 Get-Command 确认可执行文件和版本。优先匹配仓库锁定版本。受限环境无法 restore 时可用已安装的同版全局工具，缺工具就说明缺项。

```powershell
# 以下示例使用 PATH 中已核准版本。$cs、$xaml 为已核准路径数组，$config 是仓库的 XAML 配置绝对路径
if ($cs.Count) { $csharpier = (Get-Command csharpier -CommandType Application -ErrorAction Stop).Source }
if ($xaml.Count) { $xstyler = (Get-Command xstyler -CommandType Application -ErrorAction Stop).Source }
if ($cs.Count) {
    & $csharpier format @cs
    if ($LASTEXITCODE) { throw "CSharpier format failed" }
    & $csharpier check @cs
    if ($LASTEXITCODE) { throw "CSharpier check failed" }
}
foreach ($file in $xaml) {
    if ($file.Contains(",")) { throw "XAML path contains a comma" }
    & $xstyler -f $file -c $config
    if ($LASTEXITCODE) { throw "XAML format failed" }
    & $xstyler -f $file -c $config -p
    if ($LASTEXITCODE) { throw "XAML check failed" }
}
```

仅检查时跳过写入命令。校验 git diff --stat、git diff --cached --stat 及新文件字节。意外大面积变更时停止并检查换行符，不覆盖并发改动。沙箱构建见下节。

## Windows 沙箱构建

构建前确认仓库根的 `/.agent-test/` 忽略规则有效、目录内无跟踪文件且不是链接。仅在隔离副本构建，不写原项目的 `bin`/`obj`。副本产物只用于检查编译错误，不拷回、不发布、不交付。

```powershell
$src = (Resolve-Path -LiteralPath "<仓库根>").Path
$tmp = Join-Path $src (".agent-test/dsh-build/" + [guid]::NewGuid().ToString("N"))
robocopy $src $tmp /E /XD .agent-test .git bin /XF .git /XJ /R:1 /W:1 /MT:8 /NFL /NDL /NJH /NJS
if ($LASTEXITCODE -ge 8) { throw "robocopy failed: $LASTEXITCODE" }
dotnet build (Join-Path $tmp "<解决方案>.slnx") -m:1 -nodeReuse:false -p:UseSharedCompilation=false --no-restore
```

- `/R:1 /W:1 /XJ` 必须保留：robocopy 默认对锁定文件重试百万次，看似卡死。
- `-m:1 -nodeReuse:false -p:UseSharedCompilation=false` 是沙箱硬要求：多节点与编译器服务的命名管道被拦，表现为「0 错误但生成失败」。
- `obj` 可复用则复用；不可用时在副本内 `dotnet restore ... -m:1 -nodeReuse:false` 离线还原（前提是全局包缓存已预热）。
- 缺包报 `NU1301`/`NU1101` 时去普通终端补包，不在沙箱重试网络；不要用 `-p:UseArtifactsOutput` 替代副本。
- 仓库 `bin`/`obj` 已是 Medium 时写不进（`CS2012 ... Access is denied`）是期望状态。

## 交付前检查

需要交付可执行文件时，在普通环境重新生成到已核实的 Medium 目录。工作区可能继承 Low 标签，仅更换终端不能改变输出目录的标签。用 `icacls` 检查目标目录和可执行文件的完整性标签，结合继承关系判断。发现 Low 或无法确认时停止交付，按宿主权限诊断流程处理。

## 失败处理

- 工具缺失或版本无法确认为仓库锁定版 → 停止并说明缺项，不换用未验证版本。
- `CSharpier format failed` / `CSharpier check failed` / `XAML format failed` / `XAML check failed` / `XAML path contains a comma` → 停止，按路径修正后重跑检查。
- 意外大面积 diff、换行或编码污染 → 停止并检查 `.gitattributes`，不覆盖并发改动。
- 仅要求检查时跳过一切写命令。

## 验证

- `git diff --stat`、`git diff --cached --stat` 与新文件字节符合预期，无范围外改动。
- 格式化后 `check`（CSharpier）与 XAML `-p` 检查均返回 0。
- 构建结果只作编译错误判据；产物留在隔离副本，不交付。

## 脚本

本技能无专用脚本，命令即接口。
