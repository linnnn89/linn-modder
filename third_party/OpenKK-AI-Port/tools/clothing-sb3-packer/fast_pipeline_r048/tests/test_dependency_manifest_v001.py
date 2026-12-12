from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from fast_pipeline_v001.dependency_v001 import SCHEMA, STATUS, validate_dependency_manifest
from fast_pipeline_v001.util import sha256_file


class DependencyManifestTests(unittest.TestCase):
    def _fixture(self, root: Path) -> tuple[Path, dict[str, str]]:
        files = {}
        dependencies = []
        for field, identifier in (
            ("blenderExe", "tool.blender"),
            ("sb3UtilityScriptExe", "tool.sb3utilityscript"),
            ("unityExe", "tool.unity"),
        ):
            path = root / (identifier + ".bin")
            path.write_bytes(identifier.encode("ascii"))
            files[field] = str(path)
            dependencies.append(
                {
                    "id": identifier,
                    "role": "process",
                    "path": str(path),
                    "sha256": sha256_file(path),
                    "bytes": path.stat().st_size,
                }
            )
        manifest = root / "dependencies.json"
        manifest.write_text(
            json.dumps({"schema": SCHEMA, "status": STATUS, "dependencies": dependencies}),
            encoding="utf-8",
        )
        return manifest, files

    def test_exact_tool_and_file_closure_passes(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            manifest, tools = self._fixture(Path(raw))
            result = validate_dependency_manifest(
                tools,
                manifest_path=manifest,
                required_ids={"tool.blender", "tool.sb3utilityscript", "tool.unity"},
                force=True,
            )
            self.assertEqual("PASS_FAST_PIPELINE_DEPENDENCY_CLOSURE_V001", result["status"])
            self.assertEqual(3, result["dependencyCount"])

    def test_dependency_mutation_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            manifest, tools = self._fixture(Path(raw))
            Path(tools["unityExe"]).write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "byte size changed|SHA-256 changed"):
                validate_dependency_manifest(
                    tools,
                    manifest_path=manifest,
                    required_ids={"tool.blender", "tool.sb3utilityscript", "tool.unity"},
                    force=True,
                )

    def test_tool_path_must_equal_its_pinned_dependency(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            manifest, tools = self._fixture(root)
            alternate = root / "alternate.bin"
            alternate.write_bytes(b"alternate")
            tools["blenderExe"] = str(alternate)
            with self.assertRaisesRegex(ValueError, "tools.blenderExe"):
                validate_dependency_manifest(
                    tools,
                    manifest_path=manifest,
                    required_ids={"tool.blender", "tool.sb3utilityscript", "tool.unity"},
                    force=True,
                )


if __name__ == "__main__":
    unittest.main()
