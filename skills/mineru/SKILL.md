---
name: mineru
description: 用户要求从 PDF、扫描件、图片、Word 或 PPT 提取内容、OCR 或转换时用 MinerU 云端 MCP。敏感文件先确认，纯文本本地读取，Excel 用表格工具。
metadata:
  trigger: 用户要求解析/读取/转写 PDF、图片或 Office 文档；或需要文档里的表格、公式、扫描件文字
---

# MinerU 云端 MCP

## 选择工具

先确认当前会话已注册 MinerU 云端 MCP 工具，以下名称以实际命名空间为准。缺失时停止并说明。凭据由宿主密钥管理器注入 MCP 服务进程，按服务端配置使用；不索取或输出原值。仅给路径或泛称读取文件时，按格式与隐私要求选择本地工具。

| 工具 | 用途 |
| --- | --- |
| `mcp__mineru__parse_documents` | 唯一的解析入口 |
| `mcp__mineru__get_ocr_languages` | 查询 OCR / 语种代码 |

上游完整的 CLI 手册保留在同目录 `UPSTREAM.md`，**只作参考，不要执行其中的 `mineru ...` 命令**。

## 纯文本读取

- Markdown、日志、纯文本、源代码和文本配置使用本地 `read` 读取。仅提供路径或要求读取文件时，按文件格式选择工具。
- 本地读取失败时，先检查路径、权限或编码。混合批次中的纯文本单独在本地读取，支持的文档再交给 MinerU。

## 调用方式

```
mcp__mineru__parse_documents({
  file_sources: [firstAbsolutePath, { source: secondAbsolutePath, pages: "1-10" }],
  // language: "ch"        // 中文默认 ch，可省略
  // enable_ocr: true      // 只有扫描件质量差时才显式打开
  // model: "html"         // 仅当来源全部是网页 URL
  // output_dir: "..."     // 需要指定落盘目录时才传
})
```

- 示例变量由调用方按授权文件解析为**绝对路径**；一次可传多个文件。
- 页码范围写 `"N"` 或 `"N-M"`，同一文件可按不同页段重复出现。
- 以返回的实际输出路径为准。仅需指定保存位置时传 output_dir。若工具返回 message，回复时原样引用。

## 能力与限制（云端）

- 以当前工具说明和服务计划为准。有授权时可用精确模式，额外支持 doc、ppt，排除 Excel。
- Flash 模式通常限 20 页、10MB，仅出 Markdown。
- Excel 使用本地表格工具读取。

## 云端没有的东西（不要尝试）

上游文档里的 flash/basic/standard/advanced 档位、`--tier`、`mineru server`、`mineru-kit`、按页/块续读（`mineru read doc:`）、search/inspect/watch/doclib 等，云端 MCP 均不支持。需要这些能力只能装本地 CLI（见 `UPSTREAM.md` 的安装章节）。

## 隐私

云端解析会把文件**上传到 mineru.net**。简历、合同、内部手册、客户资料等敏感文档，先向用户确认再上传；用户拒绝时改用本地替代（`uv run --python 3.12 --with pypdf` / PyMuPDF 文本层抽取），并说明质量差异（无版面还原、扫描件无 OCR）。

## 失败处理

- 报 `Document processing failed`：多半是网络/代理或 token 失效。仅用获准上传的无敏感内容的 1 页小 PDF 复测，判断是单文件问题还是链路问题。
- 按工具实际超时和页数限制拆分请求，避免重复提交已完成的页段。
- 扫描件识别差：开 `enable_ocr: true` 重试。
- 解析失败不要静默改用 pypdf 交差；要么按上面排查，要么告知用户质量降级并说明原因。

## 备份与回滚

- 解析只读源文件，不修改、不移动原件；指定 output_dir 时先确认目录可用且不会覆盖已有成果。
- 敏感文档上传前先取得用户确认；拒绝时改用本地替代并说明质量差异。
- 重试按页段拆到新目录，不覆盖上一次产物，保留原始 message 便于追溯。

## 验证

- 核对返回内容与文档页数、章节、表格和公式，确认语言正确；扫描质量差才启用 OCR 后复测。
- 以返回的实际输出路径为准，确认文件存在且可读；空结果或失败 message 不得当作成功。
- 本技能无专用本地脚本；`UPSTREAM.md` 仅作参考，不执行其中的 CLI 命令。
