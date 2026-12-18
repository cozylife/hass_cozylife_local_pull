[English](README.md) | [中文](README-zh.md) | [Español](README-es.md)

> [!IMPORTANT]
> CozyLife 团队推荐使用 [hass_cozylife_with_cli](https://github.com/doit-open-org/hass_cozylife_with_cli)。

# CozyLife & Home Assistant

本集成由 CozyLife 团队维护，支持在 Home Assistant 中通过局域网控制 CozyLife 设备。

已在 Home Assistant Core **2026.12.2** 上验证兼容性。最低支持版本尚未确定。

## 支持的设备

- **灯具**支持可调色温的彩灯（RGBCW）和可调色温的白光灯（CW）。
- **开关与插座**支持多路控制。对于支持分路的型号，总开关可同时控制所有分路，也可以单独控制每一路。任一分路开启时，总开关显示为开启。
- **电机**可通过开关启动和停止。
- **倒计时**适用于支持该功能的灯具、开关、插座和电机。通过数值实体设置倒计时，范围为 1 到 86,400 秒，取整数。设为 0 可取消倒计时。

## 网络要求

请确保 Home Assistant 能通过局域网访问设备。自动发现使用 User Datagram Protocol（用户数据报协议）的 6095 端口发送广播。设备控制和状态查询使用 Transmission Control Protocol（传输控制协议）的 5555 端口。

首次获取产品信息或查询未知型号时，Home Assistant 需要访问外网。集成按语言将产品信息缓存在本地，重启后会重新加载。外网中断时，仍可通过局域网控制已有缓存的型号。切换语言后可能需要重新下载产品信息。

## 安装与配置

1. 找到包含 `configuration.yaml` 的 [Home Assistant 配置目录](https://www.home-assistant.io/docs/configuration/#to-find-the-configuration-directory)。
2. 将仓库中的 `custom_components/hass_cozylife_local_pull/` 文件夹复制到 `<config>/custom_components/` 下。如果没有 `custom_components` 目录，先创建它。直接将整个仓库克隆到该目录会多出目录层级，导致 Home Assistant 找不到集成。复制后确认文件路径为 `<config>/custom_components/hass_cozylife_local_pull/manifest.json`。
3. 选择下列一种方式配置集成。

### 通过 Home Assistant 界面配置

1. 重启 Home Assistant，打开 **设置 → 设备与服务 → 添加集成**。
2. 搜索并选择 **CozyLife local**。
3. 选择产品名称语言和设备发现方式，提交配置。手动指定多个设备地址时，用英文逗号或换行分隔。

如需修改配置，打开 **设置 → 设备与服务 → CozyLife local**，点击现有配置项旁的三点菜单，选择 **重新配置**。

### 通过 `configuration.yaml` 配置

将以下内容添加到 `configuration.yaml`，然后重启 Home Assistant。如需手动指定设备，请取消 `ip` 和地址列表的注释，将示例地址替换为设备的局域网地址。

```yaml
hass_cozylife_local_pull:
  lang: en
  auto_discovery: true
  # ip:
  #   - "192.0.2.10"
  #   - "192.0.2.11"
```

只要 `configuration.yaml` 中保留了 `hass_cozylife_local_pull` 配置段，就无法通过 Home Assistant 界面修改配置。如需改用界面，删除整个配置段并重启 Home Assistant，然后在原有配置项中选择 **重新配置**。

### 配置项

- `lang` 指定产品信息的语言，默认值为 `en`。支持 `zh`、`en`、`es`、`pt`、`ja`、`ru`、`nl`、`ko`、`fr`、`de`。
- `auto_discovery` 控制是否自动发现设备，默认值为 `true`。开启后，集成在启动时扫描一次，之后每 **60 秒**扫描一次。
- `ip` 用于指定一个或多个设备的局域网 Internet Protocol version 4（IPv4）地址，默认为空列表（`[]`）。

### 设备发现方式

- **仅自动发现**时，设置 `auto_discovery: true`，不配置 `ip`。
- **自动发现与手动指定并用**时，设置 `auto_discovery: true`，同时在 `ip` 中补充广播无法到达的设备地址。
- **仅手动指定**时，设置 `auto_discovery: false`，并在 `ip` 中填写至少一个有效的设备地址，否则集成加载失败。

## 常见问题与日志

- **找不到集成**时，检查 `manifest.json` 的路径，确认复制集成后已重启 Home Assistant。如果使用 `configuration.yaml`，还要检查缩进。
- **未发现设备或设备不可用**时，若已开启自动发现，可等待下一轮扫描。若手动指定了设备，请核对地址。确认设备在线、路由器未开启客户端隔离，并检查网络是否允许上述端口通信。
- **无法识别型号或缺少分路开关**时，检查 Home Assistant 能否访问外网获取产品信息。只有产品信息明确标注了多个分路，集成才会创建独立的分路开关。
- **查看日志**时，打开**设置 → 系统 → 日志**，搜索 `hass_cozylife_local_pull`，查看启动和操作失败前后的记录。更多方法见 [Home Assistant 故障排查文档](https://www.home-assistant.io/docs/configuration/troubleshooting/)。

## 反馈

请[提交问题单](https://github.com/cozylife/hass_cozylife_local_pull/issues)，或发送邮件至 [info@cozylife.app](mailto:info@cozylife.app)，主题为 `hass support`。请提供 Home Assistant Core 版本、设备型号和复现步骤。附上日志片段前，请删除凭据、设备标识和网络地址。

## 待支持

- 传感器

## 许可证

本项目采用 [MIT License（MIT 许可证）](LICENSE)。
