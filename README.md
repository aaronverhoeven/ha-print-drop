# Print Drop for Bambu Lab

Send sliced files to a Bambu Lab printer from Home Assistant, and start printing them. It works from the Home Assistant app on your phone, also away from home if you can reach Home Assistant there.

- Pick a file, check the plate preview, print time and filament, then press Print.
- Filaments are matched to the spools in your AMS by material and color. You can change the match.
- Files already on the printer's SD card can be printed again or deleted.
- Everything stays on your network: no Bambu Lab account or cloud is used.

> **Status:** tested against a simulated P1S, not yet on a real printer. Stay near the printer for your first prints.

## What you need

- Home Assistant 2026.10 or newer, on the same network as the printer.
- An SD card in the printer.
- **LAN Only Mode and Developer Mode** to start prints. Without Developer Mode the printer's firmware refuses start commands from other software. LAN Only Mode disconnects Bambu Handy and the Bambu Lab cloud.
- **Sliced files.** Print Drop doesn't slice. In Bambu Studio, slice the plate and use *File > Export > Export plate sliced file* to get a `.gcode.3mf`. STL files and unsliced projects are refused with an explanation.

It is written for the P1S. Other models use the same protocol, but nobody has tried them.

## Install

1. [Add this repository to your Marketplace](https://my.home-assistant.io/redirect/hacs_repository/?owner=aaronverhoeven&repository=ha-print-drop&category=integration), the built-in successor of HACS. Or go to *Settings > Marketplace > Add from link* and enter `aaronverhoeven/ha-print-drop`. On Home Assistant 2026.10, use *Custom repositories* in the HACS menu.
2. Select *Install*, and restart Home Assistant if it asks you to.
3. [Add the integration](https://my.home-assistant.io/redirect/config_flow_start/?domain=print_drop), or find *Print Drop for Bambu Lab* under *Settings > Devices & services > Add integration*.
4. Enter the IP address and access code. Both are on the printer's screen under *Settings > WLAN*. Give the printer a fixed address in your router.

*Print Drop* then appears in the sidebar for administrators.

## Automations

The `print_drop.send_file` action sends a file that Home Assistant can read, for example from its media folder:

```yaml
action: print_drop.send_file
data:
  config_entry_id: YOUR_PRINTER
  path: /media/prints/bracket.gcode.3mf
  start: true
  plate_clear: true # you are sure that the build plate is empty
```

The *File transfer* sensor shows whether the last file was sent, started or failed.

## Safety

- A print only starts after you confirm that the build plate is empty. The printer doesn't check this. If the [Bambu Lab integration](https://github.com/greghesp/ha-bambulab) provides a camera for the same printer, its picture is shown next to the question.
- Files sliced for another model, or for another material than the chosen spool, need an extra confirmation.
- The access code is stored in Home Assistant's configuration. It isn't logged or included in diagnostics. By default it is only sent to a device whose certificate is signed by Bambu Lab and names your printer's serial number.
- Uploaded files are deleted from Home Assistant after they are sent, or after a day.

## Limits

- Files can be up to 500 MB. Remote access through a proxy may allow less. Cloudflare, for example, stops at 100 MB on its free plan.
- One file is sent at a time per printer.

## Development

```sh
pip install -r requirements_test.txt
pytest
```

The tests run against `tests/fake_printer.py`, a small stand-in for a P1S.

## Credits

The [ha-bambulab](https://github.com/greghesp/ha-bambulab) project (MIT license) worked out much of how these printers behave. The Bambu Lab CA certificates come from there.

This project isn't affiliated with Bambu Lab.

## License

[GPL-3.0](LICENSE)
