"""Separate captured rest-matrix authority from actual clothing rebinding.

An explicitly pinned same-frame failure witness can disqualify a captured branch
from automatic native binding. It does not alter matrices or weights, invent an
implant, or grant a successful runtime/visual result.
"""
from .auxiliary_runtime_coverage_v001 import _read_pin, _rooted, resolve_native_paths
from .util import require_file
from pathlib import Path


def resolve_runtime_native_paths(authority, rig_root):
    native = resolve_native_paths(authority, rig_root)
    branches = authority.get("runtimeUnavailableNativeBranches", [])
    if not branches:
        return native
    if native is None or not isinstance(branches, list):
        raise ValueError("Runtime native exclusions require exact native matrix authority")
    excluded = set()
    for branch in branches:
        root = _rooted(branch["rootPath"], rig_root)
        if root != branch["rootPath"] or root not in native or root == rig_root:
            raise ValueError("Runtime unavailable branch must be a captured root-relative descendant")
        if any(root == old or root.startswith(old + "/") or old.startswith(root + "/") for old in excluded):
            raise ValueError("Duplicate or overlapping runtime unavailable branches")
        witnesses = branch.get("witnesses")
        if not isinstance(witnesses, list) or not witnesses:
            raise ValueError("Runtime unavailable branch requires pinned failure witnesses")
        for witness in witnesses:
            capture = _read_pin(witness["capture"], "runtime null binding capture")
            pin = witness["skinReport"]
            report = require_file(Path(pin["path"]), sha256=pin["sha256"], label="source palette witness").read_text(encoding="utf-8-sig")
            if (capture.get("schema") != "kkchara.live-rig-capture.v1" or capture.get("sameFrame") is not True
                    or capture.get("frameStart") != capture.get("frameEnd")):
                raise ValueError("Runtime binding evidence must be an actual same-frame KKLive capture")
            palette, metadata = {}, {}
            for line in report.splitlines():
                cells = line.split("\t")
                if cells[0] == "BONE":
                    index = int(cells[1])
                    if index in palette:
                        raise ValueError("Duplicate source palette index")
                    palette[index] = _rooted(cells[2], rig_root)
                elif cells[0].startswith("#") and len(cells) == 2:
                    metadata[cells[0]] = cells[1]
            bones = capture["bones"]
            if (metadata.get("#status") != "PASS_CANDIDATE_RENDERER_SKIN_WORLD_CLOSURE_V002"
                    or metadata.get("#renderer") != capture["renderer"]["name"]
                    or int(metadata.get("#vertexCount", -1)) != capture["mesh"]["vertexCount"]
                    or set(palette) != set(range(len(bones)))
                    or int(metadata.get("#boneCount", -1)) != len(bones)):
                raise ValueError("Runtime capture identity/counts differ from source palette witness")
            positive_null = []
            for index, bone in enumerate(bones):
                if bone.get("index") != index:
                    raise ValueError("Runtime palette index ordering differs")
                if not bone["isNull"]:
                    if bone["name"] != palette[index].rsplit("/", 1)[-1]:
                        raise ValueError("Runtime populated palette differs from source witness")
                elif bone.get("positiveVertexCount", 0) > 0:
                    positive_null.append(palette[index])
            if not any(p == root or p.startswith(root + "/") for p in positive_null):
                raise ValueError("Unavailable branch has no witnessed positive-weight null bone")
        excluded.add(root)
    return {p for p in native if not any(p == root or p.startswith(root + "/") for root in excluded)}
