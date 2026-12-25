"""Update error_texts.json from the list that ha-bambulab collects from Bambu Lab."""

import gzip
import json
from pathlib import Path
from urllib.request import urlopen

URL = (
    "https://raw.githubusercontent.com/greghesp/ha-bambulab/main/custom_components"
    "/bambu_lab/pybambu/hms_error_text/hms_en.json.gz"
)
TARGET = Path(__file__).parents[1] / "custom_components/print_drop/error_texts.json"
# Their model names and ours, for texts that only apply to some printers.
MODELS = {
    "X1C": "X1 Carbon",
    "X1": "X1",
    "X1E": "X1E",
    "P1P": "P1P",
    "P1S": "P1S",
    "A1MINI": "A1 mini",
    "A1": "A1",
    "P2S": "P2S",
}


def main() -> None:
    """Keep the texts for all printers under "", and for one model under its name."""
    with urlopen(URL) as response:
        errors = json.loads(gzip.decompress(response.read()))["device_error"]
    result: dict[str, dict[str, str]] = {}
    for code, texts in sorted(errors.items()):
        found: dict[str, str] = {}
        for text, models in texts.items():
            text = " ".join(text.split())
            for model in models or [""]:
                if text and (model == "" or model in MODELS):
                    found.setdefault(MODELS.get(model, ""), text)
        if found:
            result[code] = found
    TARGET.write_text(
        json.dumps(result, indent=0, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(f"{len(result)} errors")


if __name__ == "__main__":
    main()
