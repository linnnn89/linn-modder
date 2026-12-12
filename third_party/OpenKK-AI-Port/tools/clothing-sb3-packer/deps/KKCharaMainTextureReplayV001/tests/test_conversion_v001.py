import importlib.util
import json
from pathlib import Path
import shutil
import subprocess

from PIL import Image
import pytest


SPEC = importlib.util.spec_from_file_location("conversion_v001", Path(__file__).resolve().parents[1] / "conversion_v001.py")
conversion = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(conversion)


def fixture(tmp_path):
    image = tmp_path / "source.png"
    rgba = Image.new("RGBA", (2, 1), (50, 100, 150, 0))
    rgba.putpixel((1, 0), (80, 90, 100, 173))
    rgba.save(image)
    descriptor = {"path": str(image), "sha256": conversion.sha256(image), "uvScale": [2, 1], "uvOffset": [.2, 0]}
    doc = {"materials": [{"textureId": "Main"}, {"textureId": "Main"}],
           "textures": {"Main": descriptor, "MatCap": {"role": "INVENTORY_ONLY_MATCAP"}}}
    parameters = tmp_path / "parameters.json"
    parameters.write_text(json.dumps(doc))
    converter = tmp_path / "PS_to_KK_Color.cmd"
    for suffix in (".cmd", ".ps1", ".cube"):
        converter.with_suffix(suffix).write_text("fixture")
    ffmpeg = tmp_path / "ffmpeg.exe"
    ffmpeg.write_bytes(b"fixture executable")
    return parameters, converter, ffmpeg, doc


def test_main_texture_selection_deduplicates_and_omits_matcap(tmp_path):
    parameters, _, _, _ = fixture(tmp_path)
    assert list(conversion.primary_textures(parameters)) == ["Main"]


def test_preserves_alpha_parameters_and_pins_without_touching_source(tmp_path, monkeypatch):
    parameters, converter, ffmpeg, doc = fixture(tmp_path)
    calls = []
    def runner(command, **kwargs):
        calls.append(command)
        assert kwargs["env"]["KK_HEADMOD_FFMPEG"] == str(ffmpeg.resolve())
        shutil.copyfile(command[-2], command[-1])
        return subprocess.CompletedProcess(command, 0, "Saved", "")
    monkeypatch.setattr(conversion.subprocess, "run", runner)
    result = conversion.convert_material_parameters(parameters, tmp_path / "output", converter=converter, ffmpeg=ffmpeg)
    assert len(calls) == 1
    assert result["textureCount"] == 1
    row = result["textures"]["Main"]
    assert row["alphaExactlyPreserved"] and row["alphaChangedPixelCount"] == 0
    assert row["uvScale"] == [2, 1] and row["uvOffset"] == [.2, 0]
    assert row["sourceSha256"] == doc["textures"]["Main"]["sha256"]
    assert row["sha256"] == conversion.sha256(Path(row["convertedPath"]))
    assert result["converter"]["sha256"] == conversion.sha256(converter)
    with pytest.raises(ValueError, match="converted manifest"):
        conversion.primary_textures(Path(result["manifestPath"]))
    with pytest.raises(FileExistsError):
        conversion.convert_material_parameters(parameters, tmp_path / "output", converter=converter, ffmpeg=ffmpeg)


@pytest.mark.parametrize("failure", ["alpha", "dimensions", "returncode"])
def test_conversion_failure_never_emits_success_manifest(tmp_path, monkeypatch, failure):
    parameters, converter, ffmpeg, _ = fixture(tmp_path)
    def runner(command, **kwargs):
        if failure != "returncode":
            image = Image.open(command[-2]).convert("RGBA")
            if failure == "alpha":
                image.putalpha(255)
            else:
                image = image.resize((1, 1))
            image.save(command[-1])
        return subprocess.CompletedProcess(command, 1 if failure == "returncode" else 0, "", "")
    monkeypatch.setattr(conversion.subprocess, "run", runner)
    output = tmp_path / "output"
    with pytest.raises((ValueError, RuntimeError)):
        conversion.convert_material_parameters(parameters, output, converter=converter, ffmpeg=ffmpeg)
    assert not (output / "conversion-manifest-v001.json").exists()


def test_source_pin_mismatch_fails_before_creating_output(tmp_path):
    parameters, converter, ffmpeg, doc = fixture(tmp_path)
    doc["textures"]["Main"]["sha256"] = "0" * 64
    parameters.write_text(json.dumps(doc))
    with pytest.raises(ValueError, match="SHA256 differs"):
        conversion.convert_material_parameters(parameters, tmp_path / "output", converter=converter, ffmpeg=ffmpeg)
    assert not (tmp_path / "output").exists()


@pytest.mark.parametrize("mutation", ["converted", "traversal", "inventory"])
def test_unsafe_or_already_converted_descriptors_are_rejected(tmp_path, mutation):
    parameters, _, _, doc = fixture(tmp_path)
    if mutation == "converted":
        doc["textures"]["Main"]["convertedPath"] = "previous.png"
    elif mutation == "traversal":
        doc["materials"][0]["textureId"] = "../escape"
    else:
        doc["textures"]["Main"]["role"] = "INVENTORY_ONLY_MATCAP"
    parameters.write_text(json.dumps(doc))
    with pytest.raises(ValueError):
        conversion.primary_textures(parameters)
