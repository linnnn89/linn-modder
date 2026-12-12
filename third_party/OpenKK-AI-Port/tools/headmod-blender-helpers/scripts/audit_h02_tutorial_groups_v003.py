"""Fresh-open audit overlay for the H02 V003 visual-recipe candidate."""

from __future__ import annotations

import importlib.util
from pathlib import Path


def load_base_module():
    path = Path(__file__).with_name("audit_h02_tutorial_groups.py")
    spec = importlib.util.spec_from_file_location("h02_tutorial_audit_base_v002", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load base H02 tutorial audit: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main() -> None:
    base = load_base_module()
    base.EXPECTED_BUILD_STATUS = (
        "CANDIDATE_H02_TUTORIAL_GROUPS_V003_VISUAL_RECIPES_BUILT_PENDING_FRESH_OPEN_AUDIT_AND_USER_REVIEW"
    )
    base.AUDIT_STATUS = (
        "CANDIDATE_H02_TUTORIAL_3_GROUP_92_KEY_V003_FRESH_OPEN_READY_FOR_USER_REVIEW_NOT_SB3_ACCEPTED"
    )
    base.main()


if __name__ == "__main__":
    main()
