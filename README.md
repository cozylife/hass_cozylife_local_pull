[English](README.md) | [中文](README-zh.md) | [Español](README-es.md)

> [!IMPORTANT]
> The CozyLife team recommends [hass_cozylife_with_cli](https://github.com/doit-open-org/hass_cozylife_with_cli).

# CozyLife & Home Assistant

This integration lets Home Assistant control CozyLife devices over your local network. It is maintained by the CozyLife team.

Compatibility has been verified with Home Assistant Core **2026.12.2**. The minimum supported version has not been established.

## Supported devices

- **Lights** — Color lights with adjustable white temperature (RGBCW) and tunable white lights (CW).
- **Switches and plugs** — On supported multi-channel models, the main switch controls all channels and each channel has its own switch. The main switch shows **on** when any channel is on.
- **Motors** — Use the switch to start and stop the motor.
- **Countdowns** — Lights, switches, plugs and motors that support a countdown expose a number entity. Set a whole number of seconds from 1 to 86,400, or set 0 to cancel.

## Network requirements

Home Assistant must be able to reach the devices on your local network. Automatic discovery uses User Datagram Protocol broadcasts on port 6095. Device control and state queries use Transmission Control Protocol on port 5555.

Home Assistant needs internet access to download product information for the first time or to look up an unknown model. The integration saves the product catalog locally for each language and loads it again after a restart. Devices with cached product information can be controlled without internet access. Changing the language may require a new download.

## Installation and configuration

1. Find the [Home Assistant configuration directory](https://www.home-assistant.io/docs/configuration/#to-find-the-configuration-directory) containing `configuration.yaml`.
2. Copy the repository's `custom_components/hass_cozylife_local_pull/` folder into `<config>/custom_components/`. Create `custom_components` if needed. Cloning the entire repository into that directory adds extra nesting and prevents Home Assistant from finding the integration. Check that the manifest is at `<config>/custom_components/hass_cozylife_local_pull/manifest.json`.
3. Choose one of the two setup methods below.

### Set up in Home Assistant

1. Restart Home Assistant, then go to **Settings → Devices & services → Add integration**.
2. Search for **CozyLife local** and select it.
3. Choose the product language and discovery settings, then submit the form. Separate multiple device addresses with commas or line breaks.

To change the settings later, open **Settings → Devices & services → CozyLife local**. Open the three-dot menu next to the existing entry and select **Reconfigure**.

### Set up in `configuration.yaml`

Add the following section to `configuration.yaml` and restart Home Assistant. To specify devices manually, uncomment `ip` and its list, then replace the example addresses with your devices’ local addresses.

```yaml
hass_cozylife_local_pull:
  lang: en
  auto_discovery: true
  # ip:
  #   - "192.0.2.10"
  #   - "192.0.2.11"
```

While the `hass_cozylife_local_pull` section remains in `configuration.yaml`, you cannot edit the settings in the Home Assistant interface. To switch to the interface, remove the entire section, restart Home Assistant and select **Reconfigure** on the existing entry.

### Configuration options

- `lang` selects the product catalog language. The default is `en`. Supported values are `zh`, `en`, `es`, `pt`, `ja`, `ru`, `nl`, `ko`, `fr` and `de`.
- `auto_discovery` enables automatic discovery by default (`true`). When enabled, the integration scans at startup and every **60 seconds**.
- `ip` lists the local Internet Protocol version 4 (IPv4) addresses of one or more devices. It defaults to an empty list (`[]`).

### Device discovery

- **Automatic only** — Set `auto_discovery: true` and omit `ip`.
- **Automatic and manual** — Set `auto_discovery: true` and use `ip` to add devices that broadcasts cannot reach.
- **Manual only** — Set `auto_discovery: false` and list at least one valid device address under `ip`. Without a valid address, the integration fails to load.

## Troubleshooting

- **Integration missing** — Check the `manifest.json` path and restart Home Assistant after copying the integration. If you use `configuration.yaml`, also check the indentation.
- **Device missing or unavailable** — If automatic discovery is enabled, wait for the next scan. For manually added devices, verify the configured addresses. Check that the device is online, that the router allows devices to communicate with each other and that the network permits the traffic listed above.
- **Unknown model or missing channels** — Check internet access for the product catalog download. Individual channel switches appear only when the product information identifies multiple channels.
- **View logs** — Open **Settings → System → Logs** and search for `hass_cozylife_local_pull`. Check entries around startup and the failed operation. See [Home Assistant troubleshooting](https://www.home-assistant.io/docs/configuration/troubleshooting/) for help collecting logs.

## Feedback

[Open an issue](https://github.com/cozylife/hass_cozylife_local_pull/issues) or email [info@cozylife.app](mailto:info@cozylife.app) with the subject `hass support`. Include the Home Assistant Core version, device model and steps to reproduce the problem. Remove credentials, device identifiers and network addresses from any log excerpts.

## Planned support

- Sensors

## License

This project is licensed under the [MIT License](LICENSE).
