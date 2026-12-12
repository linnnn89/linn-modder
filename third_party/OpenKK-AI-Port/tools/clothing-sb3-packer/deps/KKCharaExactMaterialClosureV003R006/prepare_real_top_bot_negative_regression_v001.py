from __future__ import annotations

import hashlib
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parent
PROJECT = Path(
    r"<OPENKK_ROOT>\projects\exusiai-new-covenant-koikatu-port\20-clothing\p4-normal-states-v040-v3"
)
PLUGIN = ROOT / "KKLiveMaterialAppearanceClosureV003R006.dll"
REGRESSION = ROOT / "real-sb3-negative-regression-v001"
TOP_BIND_LOG = (
    ROOT.parent
    / "KKCharaExactMaterialClosureV003R005"
    / "real-sb3-regression-v002"
    / "evidence"
    / "37-bind-appearance-v003.log"
)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()


def main() -> int:
    if REGRESSION.exists():
        raise FileExistsError(f"Versioned regression root exists: {REGRESSION}")
    jobs = REGRESSION / "jobs"
    jobs.mkdir(parents=True)
    top_opaque = [
        line.strip().strip('"').strip()
        for line in TOP_BIND_LOG.read_text(encoding="utf-8-sig").splitlines()
        if line.strip().startswith("Failed to load MonoBehaviour ")
    ]
    if len(top_opaque) != 27 or len(set(top_opaque)) != 27:
        raise RuntimeError("Expected exactly 27 unique TOP opaque MonoBehaviour diagnostics")
    bot_opaque = ["Failed to load MonoBehaviour 6 PathID=1122 : 给定关键字不在字典中。"]
    for slot, category, opaque in (
        ("top", "co_top", top_opaque),
        ("bot", "co_bot", bot_opaque),
    ):
        source_job = PROJECT / slot / "exact-material-job-v040-v002.json"
        document = json.loads(source_job.read_text(encoding="utf-8-sig"))
        document["appearancePluginDll"] = str(PLUGIN)
        document["appearancePluginDllSha256"] = sha256(PLUGIN)
        document["outputBundle"] = str(
            REGRESSION
            / slot
            / "abdata"
            / "chara"
            / category
            / f"exusiai_ncv_{slot}_r006_negative_regression_v001.unity3d"
        )
        document["evidenceRoot"] = str(REGRESSION / slot / "evidence")
        document["expectedDiagnostics"]["bind"] = opaque
        document["expectedDiagnostics"]["cleanup"] = opaque + opaque
        document["expectedDiagnostics"]["audit"] = opaque
        job = jobs / f"{slot}-real-sb3-negative-regression-job-v001.json"
        job.write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(job)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
