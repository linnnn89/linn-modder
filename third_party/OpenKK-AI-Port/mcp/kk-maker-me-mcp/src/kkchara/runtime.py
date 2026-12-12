from __future__ import annotations

from pathlib import Path

REQUEST_FILENAMES = {
    "apply": "apply-fit.request",
    "capture": "capture.request",
    "capture-tpose": "capture-tpose.request",
    "capture-head-hair": "capture-head-hair.request",
    "sample": "sample-response.request",
    "sample-abmx": "sample-abmx-response.request",
    "maker": "enter-female-maker.request",
}


def create_runtime_request(action: str, game_root: str | Path) -> Path:
    try:
        filename = REQUEST_FILENAMES[action]
    except KeyError as exc:
        raise ValueError(f"unsupported runtime action: {action!r}") from exc

    root = Path(game_root).resolve()
    if not root.is_dir() or not (root / "BepInEx").is_dir():
        raise FileNotFoundError(f"Koikatu/BepInEx game root was not found: {root}")
    request_directory = root / "UserData" / "KKChara"
    request_directory.mkdir(parents=True, exist_ok=True)
    request = request_directory / filename
    request.touch(exist_ok=False)
    return request
