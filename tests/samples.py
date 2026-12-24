"""Makes small sliced files."""

import io
import json
import zipfile


def sliced(
    plates=((1, ((1, "PLA", "#9B9EA0"),)),),
    colors=1,
    model="C12",
    thumbnail=b"\x89PNG\r\n\x1a\nfake",
    padding=0,
):
    """Return a sliced 3MF as Bambu Studio lays it out."""
    info = ["<config><header/>"]
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for index, filaments in plates:
            archive.writestr(f"Metadata/plate_{index}.gcode", "G28\n")
            archive.writestr(f"Metadata/plate_{index}.png", thumbnail)
            archive.writestr(
                f"Metadata/plate_{index}.json", '{"bed_type": "textured_plate"}'
            )
            info.append(
                f'<plate><metadata key="index" value="{index}"/>'
                f'<metadata key="printer_model_id" value="{model}"/>'
                '<metadata key="nozzle_diameters" value="0.4"/>'
                '<metadata key="prediction" value="5460"/>'
                '<metadata key="weight" value="23.51"/>'
            )
            info += [
                f'<filament id="{i}" type="{t}" color="{c}" used_g="11.7"/>'
                for i, t, c in filaments
            ]
            info.append("</plate>")
        info.append("</config>")
        archive.writestr("Metadata/slice_info.config", "".join(info))
        archive.writestr(
            "Metadata/project_settings.config",
            json.dumps({"filament_colour": ["#FFFFFF"] * colors}),
        )
        archive.writestr("3D/3dmodel.model", b"\0" * padding)
    return buffer.getvalue()


def unsliced():
    """Return a 3MF that was never sliced."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("3D/3dmodel.model", "<model/>")
    return buffer.getvalue()
