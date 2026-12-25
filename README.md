# Print Drop for Bambu Lab

Send sliced files to a Bambu Lab printer from Home Assistant, and start printing them. It works from the Home Assistant app on your phone, also away from home if you can reach Home Assistant there.

- Pick a file, check the plate preview, print time and filament, then press Print.
- Filaments are matched to the spools in your AMS by material and color. You can change the match.
- Files already on the printer's SD card can be printed again or deleted.
- Follow the print with the camera, temperatures and time left. Pause, resume or stop it, and change its speed or the light.
- When the printer reports an error, see what it means and what to do.
- An optional print watcher shows camera photos to an AI while printing, and pauses the print and alerts you when it has failed.
- No Bambu Lab account or cloud is used. Nothing leaves your network, unless you choose an online AI for the watcher.

> **Status:** tested against a simulated P1S, not yet on a real printer. Stay near the printer for your first prints.

## What you need

- Home Assistant 2026.10 or newer, on the same network as the printer.
- An SD card in the printer.
- **LAN Only Mode and Developer Mode** to start and control prints. Without Developer Mode the printer's firmware refuses commands from other software. LAN Only Mode disconnects Bambu Handy and the Bambu Lab cloud.
- **Sliced files.** Print Drop doesn't slice. In Bambu Studio or OrcaSlicer, slice the plate and use *File > Export > Export plate sliced file* to get a `.gcode.3mf`. STL files and unsliced projects are refused with an explanation.

It is written for the P1S. Other models use the same protocol, but nobody has tried them.

## Install

1. [Add this repository to your Marketplace](https://my.home-assistant.io/redirect/hacs_repository/?owner=aaronverhoeven&repository=ha-print-drop&category=integration), the built-in successor of HACS. Or go to *Settings > Marketplace > Add from link* and enter `aaronverhoeven/ha-print-drop`. On Home Assistant 2026.10, use *Custom repositories* in the HACS menu.
2. Select *Install*, and restart Home Assistant if it asks you to.
3. [Add the integration](https://my.home-assistant.io/redirect/config_flow_start/?domain=print_drop), or find *Print Drop for Bambu Lab* under *Settings > Devices & services > Add integration*.
4. Enter the IP address and access code. Both are on the printer's screen under *Settings > WLAN*. Give the printer a fixed address in your router.

*Print Drop* then appears in the sidebar for administrators.

The camera picture comes from the [Bambu Lab integration](https://github.com/greghesp/ha-bambulab), or from any other camera that you choose in the watcher's settings.

## Dashboard card

Everything on the Print Drop page also works as a card. Edit a dashboard, select *Add card* and choose *Print Drop*, or add it as YAML:

```yaml
type: custom:print-drop-card
```

Like the page, it only works for administrators. Reload the browser or app once after installing or updating.

## Print watcher

The watcher works with any Home Assistant [AI Task](https://www.home-assistant.io/integrations/ai_task/) entity that can read images, such as a local model in Ollama or an online service.

1. Add an AI integration to Home Assistant, with an AI task that uses a model that can read images.
2. On the Print Drop page, open the watcher's settings and select the gear next to your printer. Choose the AI, the phones to notify, and what happens when a print fails: pause (the default), stop, or only notify.
3. Turn on the watcher, and send yourself a test alert.

From the first layer on, it checks a photo every minute. You can set 30 seconds to 15 minutes. It reacts only when three photos in a row clearly show a failure. If it isn't sure, it does nothing. If you resume a print that it paused, it only sends alerts for the rest of that print. It also tells you when its checks stop working.

An AI makes mistakes. It can miss a failure or pause a good print, and small local models do so more often. It is no fire or safety protection. With an online AI, the photos go to that provider and each check costs a little.

For Ollama, `qwen3-vl:4b-instruct` needs about 3.3 GB plus working memory. Set *Keep alive* to 120 seconds, or the model stays in the graphics card's memory after the print.

*Compare with earlier layers* is off at first. When it is on, up to two earlier photos go with the current one: the watcher keeps the first good photo of every five layers (around layer 1, 5, 10 and so on), or of as many layers as you choose in its settings. This can help to spot spaghetti or a part that moved. Checks take longer, the model needs room for three photos (about 3,500 tokens of context with `qwen3-vl:4b-instruct`), and small models aren't good at comparing, so watch how it does.

In the settings, *Check at every new layer* replaces the time between checks. A layer that takes long is still checked every 10 minutes.

For your own automations there is a *Print watcher* switch, a *Print watcher status* sensor and an image with the last photo.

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

The [ha-bambulab](https://github.com/greghesp/ha-bambulab) project (MIT license) worked out much of how these printers behave. The Bambu Lab CA certificates and the explanations of error codes come from there. `scripts/update_error_texts.py` updates the explanations.

This project isn't affiliated with Bambu Lab.

## License

[GPL-3.0](LICENSE)
