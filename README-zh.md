[English](README.md) | [中文](README-zh.md)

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

## 安装与设备发现

1. 找到包含 `configuration.yaml` 的 [Home Assistant 配置目录](https://www.home-assistant.io/docs/configuration/#to-find-the-configuration-directory)。
2. 将仓库中的 `custom_components/hass_cozylife_local_pull/` 文件夹复制到 `<config>/custom_components/` 下。如果没有 `custom_components` 目录，先创建它。直接将整个仓库克隆到该目录会多出目录层级，导致 Home Assistant 找不到集成。复制后确认文件路径为 `<config>/custom_components/hass_cozylife_local_pull/manifest.json`。
3. 在 `configuration.yaml` 中添加以下配置。`lang` 指定产品信息的语言，默认为 `en`，中文可填 `zh`。使用自动发现时，保留地址列表前的注释符号。

   ```yaml
   hass_cozylife_local_pull:
     lang: en
     # ip:
     #   - "192.0.2.10"
   ```

4. 重启一次 Home Assistant，打开**设置 → 设备与服务 → CozyLife local**，查看已发现的设备和实体。

集成在启动时自动发现设备，之后每 **60 秒**扫描一次。新设备联网后，等待下一轮扫描即可。如果广播无法到达设备，取消示例中两行地址配置的注释，将示例地址替换为设备的局域网地址，重启 Home Assistant 使配置生效。手动指定地址后，自动发现仍然有效。

## 排除倒计时历史记录（可选）

倒计时运行期间，集成每秒更新一次剩余时间。如果不需要 [Recorder（历史记录组件）](https://www.home-assistant.io/integrations/recorder/) 保存这些变化，可将以下规则加入 `configuration.yaml`。已有 `recorder:` 配置时，将两条规则合并到现有排除列表中。

```yaml
recorder:
  exclude:
    entity_globs:
      - number.*_countdown
      - number.*_countdown_1
```

第一条匹配灯具和电机的默认倒计时实体，第二条匹配开关和插座的默认倒计时实体。规则对**所有集成**中名称匹配的数值实体都生效。如果只想排除指定实体，或已修改实体标识，请在 `recorder.exclude.entities` 中填写实际的完整实体标识。

## 常见问题与日志

- **找不到集成**时，检查 `manifest.json` 的路径和 `configuration.yaml` 的缩进。本集成从该文件读取配置。
- **未发现设备或设备不可用**时，先等待下一轮扫描。确认设备在线、路由器未开启客户端隔离，并检查网络是否允许上述端口通信。
- **无法识别型号或缺少分路开关**时，检查 Home Assistant 能否访问外网获取产品信息。只有产品信息明确标注了多个分路，集成才会创建独立的分路开关。
- **查看日志**时，打开**设置 → 系统 → 日志**，搜索 `hass_cozylife_local_pull`，查看启动和操作失败前后的记录。更多方法见 [Home Assistant 故障排查文档](https://www.home-assistant.io/docs/configuration/troubleshooting/)。

## 反馈

请[提交问题单](https://github.com/cozylife/hass_cozylife_local_pull/issues)，或发送邮件至 [info@cozylife.app](mailto:info@cozylife.app)，主题为 `hass support`。请提供 Home Assistant Core 版本、设备型号和复现步骤。附上日志片段前，请删除凭据、设备标识和网络地址。

## 待支持

- 传感器

## 许可证

本项目采用 [MIT License（MIT 许可证）](LICENSE)。
