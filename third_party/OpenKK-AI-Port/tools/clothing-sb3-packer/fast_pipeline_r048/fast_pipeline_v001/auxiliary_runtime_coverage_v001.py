"""Read-only coverage of ALL positively weighted auxiliary bones at P5.

Native identity comes from SHA-pinned full-path evidence, never a name prefix.
This module neither modifies a rig nor invents an implant/local-root route.
"""
from __future__ import annotations

import hashlib
import math
import re
from pathlib import Path

from .util import read_json, require_file

SCHEMA = "kkchara.auxiliary-runtime-coverage.v1"
PALETTE_ALGORITHM = "KKCHARA_ORDERED_DEFORM_PALETTE_FULL_PATH_V004_SHA256"
WEIGHT_ALGORITHM = "KKCHARA_VERTEX_ORDERED_PALETTE_INDEX_F32_V004_SHA256"
NATIVE_KINDS = {"CURRENT_CHARACTER_CAPTURE_FULL_AFFINE", "PINNED_OFFICIAL_UNWEIGHTED_ROOT_FRAMEWORK",
                "CAPTURE_CHILD_WORLD_TIMES_INVERSE_LOCAL"}


def _path(value):
    if (not isinstance(value, str) or not value or value != value.strip()
            or any(c in value for c in "\\\t\n\r")
            or any(part in ("", ".", "..") for part in value.split("/"))):
        raise ValueError("A canonical full bone path is required: " + repr(value))
    return value


def _rooted(value, root):
    parts = _path(value).split("/")
    if parts.count(root) != 1:
        raise ValueError("Declared rig root must occur exactly once: " + value)
    return "/".join(parts[parts.index(root):])


def _read_pin(pin, label):
    if not isinstance(pin, dict) or not {"path", "sha256"} <= pin.keys():
        raise ValueError(label + " requires an exact SHA-pinned JSON source")
    path = require_file(Path(pin["path"]), sha256=pin["sha256"], label=label)
    return read_json(path)


def _unique_paths(rows, root, label):
    paths = [_rooted(row["path"], root) for row in rows]
    if len(paths) != len(set(paths)):
        raise ValueError(label + " contains duplicate full paths")
    return set(paths)


def resolve_native_paths(candidate_authority, rig_root):
    """Return proven native full paths, or None for an explicit legacy route.

The existing native-authority validator remains responsible for matrix/source
P3 equivalence. This helper verifies input pins and exact native path evidence.
"""
    authority = candidate_authority or {}
    policy = authority.get("rigCoordinatePolicy", "NATIVE_SEMANTIC_V004")
    if policy == "LEGACY_SOURCE_FBX_V002":
        if authority.get("nativeRigAuthority") or authority.get("nativeRigSources"):
            raise ValueError("Explicit legacy route cannot silently ignore native evidence")
        return None
    if policy != "NATIVE_SEMANTIC_V004":
        raise ValueError("Unknown native rig coordinate policy")
    sources = authority.get("nativeRigSources")
    if sources is None:
        document = _read_pin(authority.get("nativeRigAuthority"), "nativeRigAuthority")
        if (document.get("schema") != "kkchara.native-rig-authority.v1"
                or document.get("status") != "PASS_CURRENT_CHARACTER_NATIVE_RIG_AUTHORITY_V001"):
            raise ValueError("Native rig authority schema/status differs")
        rows = document.get("rows", [])
        if not rows or any(row.get("authorityKind") not in NATIVE_KINDS for row in rows):
            raise ValueError("Native rows require explicit captured/framework authority kinds")
        native = _unique_paths(rows, rig_root, "Native authority")
        auxiliary = {_rooted(p, rig_root) for p in document.get("auxiliarySourceWorldPreservedPaths", [])}
        if native & auxiliary:
            raise ValueError("Native and auxiliary authority paths overlap")
        return native
    if not isinstance(sources, dict):
        raise ValueError("nativeRigSources must be an object")
    capture = _read_pin(sources.get("nativeCapture"), "nativeCapture")
    p2 = _read_pin(sources.get("p2Report"), "p2Report")
    _read_pin(sources.get("p3Manifest"), "p3Manifest")
    catalog = _read_pin(sources.get("rootFrameworkCatalog"), "rootFrameworkCatalog")
    if (capture.get("schema") != "kkchara.native-body-snapshot.v1"
            or capture.get("poseMode") != "t-pose"):
        raise ValueError("Native path capture must be a native-body T-pose snapshot")
    capture_pin = sources["nativeCapture"]
    if not any(Path(path).resolve() == Path(capture_pin["path"]).resolve()
               and str(digest).upper() == capture_pin["sha256"].upper()
               for path, digest in p2.get("pins", {}).items()):
        raise ValueError("P2 does not pin the declared native capture")
    captured = _unique_paths(capture.get("bones", []), rig_root, "Native capture")
    declared = _unique_paths(list(p2.get("nativeBones", {}).values()), rig_root, "P2 native metadata")
    excluded = _unique_paths(p2.get("excludedCapturedNativePaths", []), rig_root, "P2 excluded capture branches")
    if not captured or captured - declared != excluded or excluded & declared:
        raise ValueError("Captured native paths require exact P2 metadata or an explicit disjoint P2 exclusion")
    # Captures can include separate native renderer branches absent from the P2
    # clothing rig. Those branches are never granted runtime native authority.
    # The native matrix derivation still requires P2 metadata for every used path.
    native = captured & declared
    # The captured child's explicit parent path establishes the height scaffold;
    # do not infer a native name from cf_* or from an arbitrary ancestor string.
    for row in capture["bones"]:
        parent = row.get("parentPath")
        if parent and rig_root in parent.split("/"):
            path = _rooted(parent, rig_root)
            if path in declared:
                native.add(path)
    if catalog.get("schema") != "kkchara.koikatu-native-template-structure-catalog.v1":
        raise ValueError("Native root framework catalog schema differs")
    roots = catalog.get("roots", [])
    prefab = sources.get("frameworkPrefab")
    if prefab is None and len(roots) == 1:
        prefab = roots[0]["name"]
    selected = [row for row in roots if row["name"] == prefab]
    if len(selected) != 1 or not any(node.get("path") == prefab + "/" + rig_root for node in selected[0].get("nodes", [])):
        raise ValueError("Exact native root framework path is missing or ambiguous")
    native.add(rig_root)
    return native


def positive_weighted_paths(skin, rig_root):
    """Read positive vectors, or the qualified V004 positive-only palette ABI.

V004 export_p3_fbx_v004.ordered_palette visits actual vertex groups and retains
only element.weight > 0. Its palette is NOT the arbitrary Unity bone array.
Unknown palette formats require actual vectors instead of being guessed.
"""
    raw_paths = skin.get("orderedPaletteFullPaths")
    if not isinstance(raw_paths, list):
        raise ValueError("Prepared skin must declare its ordered full-path palette")
    palette = [_rooted(path, rig_root) for path in raw_paths]
    if len(palette) != len(set(palette)):
        raise ValueError("Prepared palette has duplicate full paths")
    vectors = skin.get("positiveWeightVectors")
    if vectors is not None:
        if (type(skin.get("vertexCount")) is not int or skin["vertexCount"] <= 0
                or not isinstance(vectors, list) or len(vectors) != skin.get("vertexCount")):
            raise ValueError("Positive weight vectors must cover every prepared vertex")
        positive = set()
        names = skin.get("orderedPalette")
        for vertex in vectors:
            if not isinstance(vertex, list):
                raise ValueError("Invalid prepared vertex influence row")
            total, used = 0.0, set()
            for influence in vertex:
                index, weight = influence.get("paletteIndex"), influence.get("weight")
                if type(index) is not int or not 0 <= index < len(palette) or isinstance(weight, bool):
                    raise ValueError("Invalid prepared palette index or weight")
                weight = float(weight)
                if not math.isfinite(weight) or weight < 0:
                    raise ValueError("Weights must be finite and nonnegative")
                if index in used:
                    raise ValueError("Duplicate palette influence on one vertex")
                used.add(index)
                if names is not None and influence.get("bone", names[index]) != names[index]:
                    raise ValueError("Influence bone and palette index disagree")
                if weight > 0:
                    positive.add(palette[index])
                    total += weight
            if abs(total - 1.0) > 0.0001:
                raise ValueError("Prepared positive vertex weights must sum to one")
        return positive, "EXPLICIT_POSITIVE_WEIGHT_VECTORS"
    algorithms = skin.get("fingerprintAlgorithms", {})
    if (algorithms.get("bonePaletteFingerprint") != PALETTE_ALGORITHM
            or algorithms.get("positiveWeightFingerprint") != WEIGHT_ALGORITHM):
        raise ValueError("Positive-weight vectors absent and palette ABI is not qualified V004")
    if not re.fullmatch(r"[0-9A-Fa-f]{64}", str(skin.get("positiveWeightFingerprint", ""))):
        raise ValueError("Prepared positive-weight fingerprint is missing or malformed")
    digest = hashlib.sha256(b"".join(path.encode("utf-8") + b"\0" for path in raw_paths)).hexdigest().upper()
    if str(skin.get("bonePaletteFingerprint", "")).upper() != digest:
        raise ValueError("Prepared full-path palette fingerprint differs")
    if type(skin.get("vertexCount")) is not int or skin["vertexCount"] <= 0 or not palette:
        raise ValueError("Qualified prepared skin must contain positive vertices/bones")
    return set(palette), "V004_VERIFIED_POSITIVE_ONLY_PALETTE"


def validate_auxiliary_runtime_coverage(*, skins, rig_root, runtime, mapping_text, native_paths=None):
    """Return aggregated issues; no model, recipe, or runtime mutation occurs."""
    result = {"schema": SCHEMA, "status": "PASS", "issues": [], "weightedPaths": [],
              "auxiliaryWeightedPaths": [], "coveredPaths": [], "validImplantRoots": [],
              "weightEvidence": {}, "sourceModified": False}

    def issue(code, field, detail):
        result["issues"].append({"code": code, "field": field, "detail": detail})

    policy = (runtime or {}).get("rootPolicy")
    if policy not in ("DYNAMIC_SUBSET_OF_IMPLANTS", "SELF_CONTAINED_NO_IMPLANTS"):
        issue("RUNTIME_ROOT_POLICY_REQUIRED", "runtime.rootPolicy", "An explicit supported runtime root policy is required")
    native = None if native_paths is None else {_rooted(path, rig_root) for path in native_paths}
    if native is None and policy != "SELF_CONTAINED_NO_IMPLANTS":
        result["status"] = "NOT_CHECKED_RUNTIME_NATIVE_AUTHORITY_REQUIRED"
        issue("RUNTIME_NATIVE_AUTHORITY_REQUIRED", "candidateAuthority", "No native full-path authority; do not classify bones by name or implicitly choose another route")
        return result
    weighted, rigs = set(), {}
    if not isinstance(skins, dict) or not skins:
        issue("PREPARED_SKIN_REQUIRED", "preparedSkin", "At least one prepared state renderer is required")
        skins = {}
    for state, skin in skins.items():
        try:
            rig = {}
            for row in skin.get("rigRestRows", []):
                if rig_root not in row["path"].split("/"):
                    continue
                path = _rooted(row["path"], rig_root)
                if path in rig:
                    raise ValueError("Duplicate prepared rig full path: " + path)
                parent = row.get("parentPath")
                rig[path] = _rooted(parent, rig_root) if parent and rig_root in parent.split("/") else None
            if rig_root not in rig:
                raise ValueError("Declared rig root is absent")
            for path, parent in rig.items():
                if path != rig_root and (parent not in rig or parent != path.rsplit("/", 1)[0]):
                    raise ValueError("Prepared rig parent is absent or differs from full path: " + path)
            current, evidence = positive_weighted_paths(skin, rig_root)
            missing = current - rig.keys()
            if missing:
                raise ValueError("Weighted paths are absent from prepared rig: " + ", ".join(sorted(missing)))
            weighted |= current
            rigs[state] = rig
            result["weightEvidence"][state] = evidence
        except (ValueError, TypeError, KeyError, IndexError) as exc:
            issue("POSITIVE_WEIGHT_COVERAGE_EVIDENCE_INVALID", f"preparedSkin.{state}", str(exc))
    result["weightedPaths"] = sorted(weighted)
    result["auxiliaryWeightedPaths"] = sorted(weighted - native) if native is not None else []
    source_rig = rigs.get("normal", next(iter(rigs.values()), {}))
    rows, seen, declared_sources = [], set(), []
    for number, raw in enumerate(mapping_text.splitlines(), 1):
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        try:
            columns = raw.strip().split("\t")
            if len(columns) != 3 or not all(columns):
                raise ValueError("Expected owner, source, destination TSV columns")
            owner, source, destination = columns
            _path(source)
            _path(destination)
            if source != _rooted(source, rig_root) or destination != _rooted(destination, rig_root):
                raise ValueError("Implant source/destination must be declared-root-relative")
            if owner != ".":
                _path(owner)
                # P5 permits an owner outside the bone rig (e.g. prefab root or
                # clothing container). Its existence belongs to P5 Resolve;
                # a bone-only prepared snapshot cannot disprove that owner.
            declared_sources.append(source)
            if source in seen:
                raise ValueError("Duplicate implant source")
            seen.add(source)
            if source == destination or source not in source_rig or destination not in source_rig:
                raise ValueError("Implant source/destination missing or self-targeted")
            if source_rig[source] != destination:
                raise ValueError("Implant destination must equal its recorded P4 direct parent")
            if native is not None and destination not in native:
                raise ValueError("Implant destination has no exact native runtime path authority")
            if native is not None and source in native:
                raise ValueError("A native bone cannot be an auxiliary implant root")
            # An existing approved component may serve pure physics or another
            # renderer not represented by this state snapshot. Missing weights
            # here do not prove its removal is safe or its implant is illegal.
            rows.append({"line": number, "owner": owner, "source": source, "destination": destination})
        except (ValueError, TypeError) as exc:
            issue("AUXILIARY_IMPLANT_MAPPING_INVALID", f"implantMappingTsv:{number}", str(exc))
    expected = (runtime or {}).get("implantCount")
    noncomment_count = sum(bool(raw.strip()) and not raw.lstrip().startswith("#") for raw in mapping_text.splitlines())
    if type(expected) is not int or expected < 0 or expected != noncomment_count:
        issue("AUXILIARY_IMPLANT_COUNT_MISMATCH", "runtime.implantCount", "Declared count must match all non-comment TSV rows")
    roots = [row["source"] for row in rows]
    nested = set()
    for source in declared_sources:
        for other in declared_sources:
            if source != other and source.startswith(other + "/"):
                nested.update((source, other))
                issue("AUXILIARY_IMPLANT_ROOTS_OVERLAP", "implantMappingTsv", f"Nested implant roots are not independent: {other} / {source}")
    roots = sorted(set(roots) - nested)
    result["validImplantRoots"] = roots
    if policy == "SELF_CONTAINED_NO_IMPLANTS":
        if noncomment_count or expected != 0:
            issue("SELF_CONTAINED_IMPLANTS_FORBIDDEN", "runtime.rootPolicy", "Preserve the declared local self-contained route: no implants allowed")
        result["coveredPaths"] = sorted(weighted)
        result["coverageMode"] = "LOCAL_SELF_CONTAINED_HIERARCHY"
    else:
        for path in result["auxiliaryWeightedPaths"]:
            if any(path == source or path.startswith(source + "/") for source in roots):
                result["coveredPaths"].append(path)
            else:
                issue("AUXILIARY_IMPLANT_PARAMETERS_MISSING", "positiveWeightPaths", "Positively weighted auxiliary bone has no independent runtime implant root: " + path)
        result["coverageMode"] = "EXACT_NATIVE_PATHS_PLUS_AUXILIARY_IMPLANTS"
    result["status"] = "FAIL" if result["issues"] else "PASS"
    return result
