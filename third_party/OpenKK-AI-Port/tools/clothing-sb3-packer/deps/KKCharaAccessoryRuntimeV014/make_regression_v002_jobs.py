from __future__ import annotations

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parent


def rewrite(source_name: str, target_name: str, old_token: str, new_token: str, output_dir: str) -> None:
    source = ROOT / "regression" / "jobs" / source_name
    target = ROOT / "regression" / "jobs" / target_name
    if target.exists():
        return
    document = json.loads(source.read_text(encoding="utf-8"))
    encoded = json.dumps(document, ensure_ascii=False)
    encoded = encoded.replace(old_token, new_token)
    document = json.loads(encoded)
    document["outputRoot"] = str(ROOT / "regression" / output_dir)
    target.write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    rewrite(
        "head-r003-v014-v001.json",
        "head-r003-v014-v002.json",
        "exusiai_hair_r003_v014_v001",
        "exusiai_hair_r003_v014_v002",
        "head-r003-controlled-v002",
    )
    rewrite(
        "back-r003-v014-v001.json",
        "back-r003-v014-v002.json",
        "exusiai_wing_white_r003_v014_v001",
        "exusiai_wing_white_r003_v014_v002",
        "back-r003-controlled-v002",
    )
    rewrite(
        "head-r003-v014-v002.json",
        "head-r003-v014-v003.json",
        "exusiai_hair_r003_v014_v002",
        "exusiai_hair_r003_v014_v003",
        "head-r003-controlled-v003",
    )
    rewrite(
        "back-r003-v014-v002.json",
        "back-r003-v014-v003.json",
        "exusiai_wing_white_r003_v014_v002",
        "exusiai_wing_white_r003_v014_v003",
        "back-r003-controlled-v003",
    )


if __name__ == "__main__":
    main()
