from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(r"<OPENKK_ROOT>")
SOURCE_JOB = (
    ROOT
    / "projects"
    / "exusiai-new-covenant-koikatu-port"
    / "20-clothing"
    / "p4-accessories-r003-v041-v014-r005-v004-exact-material-r006-r002-v001"
    / "hair"
    / "exact-material-job-v001.json"
)
REGRESSION_ROOT = (
    ROOT
    / "toolchain"
    / "KKCharaExactMaterialClosureV003R006"
    / "real-hair-cull-authority-regression-r004-v001"
)


def main() -> None:
    if REGRESSION_ROOT.exists():
        raise FileExistsError(f"Versioned regression root already exists: {REGRESSION_ROOT}")
    document = json.loads(SOURCE_JOB.read_text(encoding="utf-8-sig"))
    document["outputBundle"] = str(
        REGRESSION_ROOT / "abdata" / "chara" / "accessory" / "hair-r004-v001.unity3d"
    )
    document["evidenceRoot"] = str(REGRESSION_ROOT / "evidence")
    document["expectedDiagnostics"]["bind"] = [
        "Failed to load MonoBehaviour 4 PathID=6 : 给定关键字不在字典中。"
    ]
    document["expectedDiagnostics"]["cleanup"] = [
        "Failed to load MonoBehaviour 4 PathID=6 : 给定关键字不在字典中。",
        "Failed to load MonoBehaviour 4 PathID=6 : 给定关键字不在字典中。",
    ]
    REGRESSION_ROOT.mkdir(parents=True, exist_ok=False)
    job = REGRESSION_ROOT / "exact-material-job-r004-v001.json"
    job.write_text(
        json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(job)


if __name__ == "__main__":
    main()
