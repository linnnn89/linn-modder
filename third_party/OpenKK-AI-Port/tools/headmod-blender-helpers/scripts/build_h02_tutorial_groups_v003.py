"""V003 visual-recipe overlay for the fail-if-exists H02 tutorial-group builder."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path


BUILD_STATUS = "CANDIDATE_H02_TUTORIAL_GROUPS_V003_VISUAL_RECIPES_BUILT_PENDING_FRESH_OPEN_AUDIT_AND_USER_REVIEW"


def load_base_module():
    path = Path(__file__).with_name("build_h02_tutorial_groups.py")
    spec = importlib.util.spec_from_file_location("h02_tutorial_builder_base_v002", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load base H02 tutorial builder: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def read_job() -> dict:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    if "--job" not in argv:
        raise RuntimeError("V003 H02 builder requires --job")
    job_path = Path(argv[argv.index("--job") + 1]).resolve()
    with job_path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def main() -> None:
    job = read_job()
    if job.get("recipeRevision") != "TUTORIAL_VISUAL_RECIPE_V003":
        raise RuntimeError(f"Unexpected H02 visual recipe revision: {job.get('recipeRevision')}")
    base = load_base_module()
    base.BUILD_STATUS = BUILD_STATUS

    # Changes are bounded to tutorial-visible special mouth semantics.  Every source
    # remains a real source-model deformation from the immutable v001 geometry donor.
    base.MOUTH_RECIPES.update(
        {
            "kuti_face.f20_0": [("kuti_face.f00_pero_cl_0", 1.6)],
            "kuti_face.f2122_licksuck_cl_0": [("kuti_face.f00_n_l_cl_0", 0.8)],
            "kuti_face.f22_suck_op_0": [
                ("kuti_face.f00_o_l_op_0", 0.85),
                ("kuti_face.f00_kuwae_op_0", 0.35),
            ],
            "kuti_face.f37_neko_op_0": [
                ("kuti_face.f00_neko_cl_0", 1.0),
                ("kuti_face.f00_o_s_op_0", 0.5),
            ],
            "kuti_face.f38_triangle_op_0": [("kuti_face.f00_san_op_0", 0.55)],
            "kuti_face.f39_transform_op_0": [("kuti_face.f00_uresi_op_0", 1.0)],
            "kuti_face.f42_tabe_op_0": [("kuti_face.f00_mogu_cl_0", 1.0)],
        }
    )

    original_render_previews = base.render_previews

    def render_previews_v003(*args, **kwargs):
        outputs = original_render_previews(*args, **kwargs)
        for item in outputs:
            old_path = Path(item["path"])
            new_path = old_path.with_name(old_path.name.replace("H02_v002_", "H02_v003_", 1))
            old_path.rename(new_path)
            item["path"] = str(new_path)
            item["bytes"] = new_path.stat().st_size
        return outputs

    base.render_previews = render_previews_v003
    base.main()


if __name__ == "__main__":
    main()
