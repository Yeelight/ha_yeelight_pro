# Local Control and Data Update Model

更新时间：2026-12-25

## 目标

本文说明 `ha_yeelight_pro` 当前的连接模式、本地网关边界和数据更新方式。本文只描述该 Home Assistant 自定义集成的实际能力，不承诺任何外部认证、品牌计划或独立技术底座。

## 当前连接模式

| 模式 | 当前用途 | 更新方式 | 说明 |
| --- | --- | --- | --- |
| Cloud | 易来账号、扫码登录、家庭和设备同步 | 轮询 + 可配置 WebSocket runtime；可选本地网关 TCP 会话 | 适合普通云端账号体验；打开 `local_gateway_control` 后控制命令优先走网关 |
| Private deployment | 私有服务端、指定家庭和可选私有推送 URL | 轮询 + 可配置 WebSocket runtime；可选本地网关 TCP 会话 | 实际网络边界取决于部署环境；`local_gateway_control` 的作用与 Cloud 相同 |
| LAN gateway | 局域网网关 TCP runtime 和一次 UDP discovery fallback | 本地 TCP 会话 | 需要可访问的网关地址、端口和协议参数 |

## 数据更新方式

- 轮询是默认全量状态刷新路径，默认间隔来自 `scan_interval`。
- 纯局域网网关 entry 不轮询，状态完全由网关推送驱动，`scan_interval` 不生效。
- Cloud/private entry 可通过 `live_updates` 使用 WebSocket 事件通知。
- Cloud 和 Private entry 可在通用设置中打开 `local_gateway_control`，默认关闭。纯局域网 entry 默认开启本地网关控制。
- Cloud 和 Private entry 打开该选项且未配置 host 时，会按局域网协议进行一次 UDP discovery fallback，再尝试建立 TCP 会话。
- 同一次按键可能同时由云端推送和网关上报，集成只触发一个事件。
- Push/LAN 属性更新进入 runtime bridge 后，会按产品 schema 重新构建 canonical runtime state，避免绕过 schema-aware 状态转换。

## 控制命令的路由

- 网关已连接时，网关协议能够寻址的目标都由网关执行。网关没有确认或返回错误时，命令报错，不会再通过云端重发。
- 网关未连接，或目标 id 不是协议能够寻址的 id 时，命令发往云端。
- 因此 Cloud/private entry 上的 `local_gateway_control` 适合由一个网关连接全部设备的家庭。家里有多个网关时，不属于该网关的设备会控制失败。
- Cloud/private entry 启动时连不上网关，会先用云端运行，并在后台每分钟重试一次。

## 云端中断

- 打开 `local_gateway_control` 的 Cloud/private entry 在云端不可达时启动，会改用网关；前提是网关连接成功并返回了设备。否则由 Home Assistant 稍后重试。
- 此时全屋灯、区域灯和只有云端才有的设备显示为不可用，已注册的网关设备继续工作。
- 在云端恢复之前，集成不新增、不移动、不清理注册表条目，选项菜单也不显示设备过滤。
- 集成在后台检查云端，恢复后自动重新加载；登录失效时会提示重新登录。

## 本地网关边界

- Cloud 和 Private entry 仅在打开 `local_gateway_control` 时启动 LAN runtime。纯局域网 entry 总会启动 LAN runtime。
- 网关不提供灯组内灯具所在的房间。LAN entry 上这些灯没有区域，需要在 Home Assistant 中手动指定一次，之后会保留。
- 网关不提供家庭节点，因此 LAN entry 没有全屋灯。
- 当前未在 manifest 中声明 `zeroconf`、`dhcp`、`ssdp` 或 `bluetooth` 自动发现 matcher。
- 不伪造自动发现能力；如果设备不能稳定提供 Home Assistant 可用的发现信号，应通过手动配置或项目侧说明处理。
- 网关地址、token、设备 ID、MAC、私有 endpoint 和原始 payload 不应出现在日志、诊断或测试报告中。
- 网关不会按请求返回电池电量：`gateway_get.node` 对情景面板等电池设备返回空 `params`，按键事件的 `params` 也只有 `key`/`count`。LAN 模式下电池 sensor 只能等网关主动推送 `bl`，在此之前显示为未知；需要电量时请使用 Cloud entry。

## 验证模板

QA 可按每个设备或网关填写：

| 字段 | 内容 |
| --- | --- |
| 设备/网关型号 | 待填写 |
| 固件版本 | 待填写 |
| 连接模式 | Cloud / Private deployment / LAN gateway |
| 网关 host/port 是否手动配置 | 待填写 |
| 关键 HA 实体 | light / switch / cover / climate / sensor / event 等 |
| 控制验证 | 待填写 |
| 状态刷新验证 | 待填写 |
| WebSocket 或 LAN 更新验证 | 待填写 |
| 已知限制 | 待填写 |

## 研发下一步

- 继续用真实样板家庭审计覆盖控制、诊断、传感器、事件和状态投影。
- 继续保持 LAN discovery helper 与 runtime 的显式边界，不把未验证的发现能力写进 manifest。
- 对每个新增本地网关行为补充脱敏测试样本和 fail-closed 生产探针。
