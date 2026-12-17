[English](README.md) | [中文](README-zh.md)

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

Home Assistant must be able to reach the devices on your local network. Discovery uses User Datagram Protocol broadcasts on port 6095. Device control and state queries use Transmission Control Protocol on port 5555.

Home Assistant needs internet access to download product information for the first time or to look up an unknown model. The integration saves the product catalog locally for each language and loads it again after a restart. Devices with cached product information can be controlled without internet access. Changing the language may require a new download.

## Installation and discovery

1. Find the [Home Assistant configuration directory](https://www.home-assistant.io/docs/configuration/#to-find-the-configuration-directory) containing `configuration.yaml`.
2. Copy the repository's `custom_components/hass_cozylife_local_pull/` folder into `<config>/custom_components/`. Create `custom_components` if needed. Cloning the entire repository into that directory adds extra nesting and prevents Home Assistant from finding the integration. Check that the manifest is at `<config>/custom_components/hass_cozylife_local_pull/manifest.json`.
3. Add the following section to `configuration.yaml`. The `lang` setting selects the product catalog language. It defaults to `en` for English. Use `zh` for Chinese. For automatic discovery, leave the address list commented out.

   ```yaml
   hass_cozylife_local_pull:
     lang: en
     # ip:
     #   - "192.0.2.10"
   ```

4. Restart Home Assistant once. Open **Settings → Devices & services → CozyLife local** to check the discovered devices and entities.

The integration scans at startup and every **60 seconds** thereafter. Newly connected devices can appear on the next scan. If broadcasts cannot reach a device, uncomment both address lines, replace the example address with the device's local address and restart Home Assistant to apply the configuration. Listed addresses supplement automatic discovery.

## Optional countdown history settings

While a countdown is active, the integration updates the remaining time every second. To skip these updates in [Recorder](https://www.home-assistant.io/integrations/recorder/), add both patterns to `configuration.yaml`. If you already have a `recorder:` section, merge the patterns into its exclusion list.

```yaml
recorder:
  exclude:
    entity_globs:
      - number.*_countdown
      - number.*_countdown_1
```

The first pattern covers the default names for lights and motors. The second covers switches and plugs. These patterns apply to **all** matching number entities across integrations. To exclude only specific or renamed entities, list their exact entity identifiers under `recorder.exclude.entities`.

## Troubleshooting

- **Integration missing** — Check the manifest path and the indentation in `configuration.yaml`. This integration reads its settings from that file.
- **Device missing or unavailable** — Wait for the next scan. Check that the device is online, that the router allows devices to communicate with each other and that the network permits the traffic listed above.
- **Unknown model or missing channels** — Check internet access for the product catalog download. Individual channel switches appear only when the product information identifies multiple channels.
- **View logs** — Open **Settings → System → Logs** and search for `hass_cozylife_local_pull`. Check entries around startup and the failed operation. See [Home Assistant troubleshooting](https://www.home-assistant.io/docs/configuration/troubleshooting/) for help collecting logs.

## Feedback

[Open an issue](https://github.com/cozylife/hass_cozylife_local_pull/issues) or email [info@cozylife.app](mailto:info@cozylife.app) with the subject `hass support`. Include the Home Assistant Core version, device model and steps to reproduce the problem. Remove credentials, device identifiers and network addresses from any log excerpts.

## Planned support

- Sensors

## License

This project is licensed under the [MIT License](LICENSE).
