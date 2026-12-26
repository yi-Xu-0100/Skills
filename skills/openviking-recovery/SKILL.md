---
name: openviking-recovery
description: 排查 OpenViking 服务健康、检索依赖、升级和恢复，含 WSL 和 Docker 部署。客户端与插件问题优先用 ov-memory-doctor。
---

# OpenViking 诊断和恢复

默认只读。先确认目标实例、当前版本、受影响操作和是否处于维护中。服务、插件与模型路由分别核对。禁止因其他停用服务端口不通而启动整个栈。

以下 `OV_*` 是本技能约定的非秘密参数，由宿主按需注入进程环境，不是服务端配置。只读取当前步骤需要的字段，不打印环境变量表。

## 只读分层检查

1. 查看当前安装的插件版本和已注册工具。缺少工具、认证错误、MCP 断链或会话不注入时，按 ov-memory-doctor 先诊断客户端。只读查询不输出密钥、完整配置或原始日志。
2. 优先用已确认指向目标实例的健康检查工具。直连检查只接受由操作员核实的完整健康检查地址 `OV_HEALTH_URL`（非凭据）。需要认证时用已配置的客户端，不把凭据放入 URL、命令行或输出。未确认目标、维护状态或访问权限时停止，不猜端口。

```powershell
# PowerShell 7；仅用于获准的无认证健康检查，不跟随重定向。
$uri = $null
if (-not [Uri]::TryCreate($env:OV_HEALTH_URL, [UriKind]::Absolute, [ref]$uri) -or
    $uri.Scheme -notin @("http", "https") -or $uri.UserInfo -or $uri.Query -or $uri.Fragment -or
    ($uri.Scheme -eq "http" -and -not $uri.IsLoopback)) {
    throw "Check OV_HEALTH_URL: HTTPS or loopback HTTP, no credentials, query or fragment"
}
try {
    $health = Invoke-RestMethod -Uri $uri -MaximumRedirection 0 -TimeoutSec 5 -ErrorAction Stop
} catch { throw "Health request failed; check target and service status locally" }
$health.version  # 仅作版本线索；按目标版本的响应结构检查健康状态
```

3. 仅按部署方式选择检查项。维护标记路径由 `OV_MAINTENANCE_FILE` 指定；如部署使用标记，先确认绝对路径和父目录可读，再用 `Test-Path -LiteralPath $env:OV_MAINTENANCE_FILE -ErrorAction Stop` 核对。缺值或读取失败不能判为未暂停。
   - WSL：用 `wsl.exe --list --running` 确认 `OV_WSL_DISTRO` 在运行；未运行则停止，不自动启动。
   - Docker：核对当前上下文和 `OV_CONTAINER` 指向的容器名或 ID；缺值或不匹配时停止。用 `docker inspect --type container --format "{{.Config.Image}} {{.State.Status}} {{.RestartCount}}" -- $env:OV_CONTAINER` 仅查镜像、状态和重启次数。若 Docker 在 WSL 内，给该命令加前缀 `wsl.exe -d $env:OV_WSL_DISTRO --`。只报告脱敏结果。
   - 其他部署：按目标平台的运维手册核对实例状态。按需对比服务侧与宿主的健康响应，区分启动失败与端口转发异常。
4. 健康检查通过仍需验证一条现有资料的检索与精确读取。超时按查询规划、向量嵌入、存储、摘要生成分别定位。只查当前配置中对应的提供方、模型和状态码，按实际路由核对各级网关，不假定所有调用共用网关。
5. 只有冷启动日志与服务就绪时间相符才考虑连接竞态。按当前插件版本核对重连行为。不要把历史重试次数当作当前事实。

## 经授权的修复

维护暂停存在时先确认暂停范围与意图。不要解除暂停或重启无关服务。先向操作员确认当前实例的运维手册与实际部署相符。
记录实例、镜像摘要、配置和卷映射。变更前保存一致性备份并核对哈希，在独立卷和隔离端口验证可还原。若归档不存在、版本不兼容或还原失败，保留原卷并停止切换。
仅操作获准的目标服务。升级或回退时让镜像、配置、索引及数据版本匹配。保留原实例和原卷直至验收。复核运行版本、健康状态、客户端检索、精确读取与原始故障，写入测试另需授权。

## 失败处理

- 客户端认证、MCP 断链、缺少工具或会话不注入 → 先走 ov-memory-doctor，不直接改服务。
- 服务未就绪 → 对照健康响应、冷启动日志与就绪时间；不相符就不当作连接竞态。
- 端口转发异常 → 对比容器内与宿主健康响应，区分服务启动失败与转发问题。
- 检索超时 → 按查询规划、向量嵌入、存储、摘要生成分别定位；WSL 未启动时先确认目标发行版，不启动整个栈。
- 健康通过但真实 search 或精确 read 失败 → 不算恢复，继续定位，不给出"健康"结论。
- 备份或独立卷验证失败 → 保留原卷并停止切换。

## 备份与回滚

修复前记录实例、镜像摘要、配置与卷映射；变更前做一致性备份并核对哈希，在独立卷和隔离端口验证可还原；保留原实例与原卷直到验收。还原失败时停止切换，不删除旧卷。

## 验证

只读分层检查全部通过，并完成一条现有资料的真实检索与精确读取；复核运行版本、健康状态与原始故障。写入测试需另行授权。本技能无专用脚本，命令即接口。
