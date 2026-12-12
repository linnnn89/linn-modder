"""JSON-driven, separately gated SB3 head construction stages."""
import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCHEMA = "kkchara.head-sb3-job.v2"
STEPS = ["compile_plugin", "read_fbx_transforms", "build_and_save", "fresh_reopen"]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def keys(value, allowed, required, label):
    require(isinstance(value, dict), label + " must be an object")
    require(not set(value) - set(allowed), label + ": unknown fields " + str(set(value) - set(allowed)))
    require(set(required) <= set(value), label + ": missing fields " + str(set(required) - set(value)))


def names(values, label, empty=True):
    require(isinstance(values, list) and (empty or len(values) > 0), label + " must be a list")
    require(all(isinstance(v, str) and v.strip() for v in values), label + " requires nonempty strings")
    require(len(values) == len(set(values)), label + " contains duplicates")


def path(value, base):
    require(isinstance(value, str) and value.strip(), "Path must be a nonempty string")
    require(not any(c in value for c in '\"\r\n'), "Unsupported character in path")
    p = Path(value)
    return str((p if p.is_absolute() else base / p).resolve())


def load_job(job_path, output_override=None, check_files=True):
    job_path = Path(job_path).resolve()
    job = json.loads(job_path.read_text(encoding="utf-8-sig"))
    keys(job, ["schema", "name", "inputs", "tools", "output", "backend"],
         ["schema", "name", "inputs", "tools", "output", "backend"], "job")
    require(job["schema"] == SCHEMA, "Unsupported job schema")
    require(isinstance(job["name"], str) and job["name"].strip(), "Missing job name")
    base = job_path.parent
    keys(job["inputs"], ["fbx", "template", "materialDonor"], ["fbx", "template", "materialDonor"], "inputs")
    keys(job["tools"], ["blender", "sb3Root"], ["blender", "sb3Root"], "tools")
    keys(job["output"], ["directory", "bundleName"], ["directory", "bundleName"], "output")
    for group in ["inputs", "tools"]:
        for field, value in job[group].items():
            job[group][field] = path(value, base)
    out = job["output"]
    out["directory"] = path(output_override, Path.cwd()) if output_override else path(out["directory"], base)
    name = out["bundleName"]
    require(isinstance(name, str) and name.endswith(".unity3d") and not any(c in name for c in '/\\:\"\r\n'),
            "bundleName must be a plain .unity3d filename")
    b = job["backend"]
    fields = ["mainRoot", "hitRoot", "rigRoot", "retainedParent", "removeNodes", "meshes", "materialDefinitions", "hit"]
    keys(b, fields, fields, "backend")
    for field in ["mainRoot", "hitRoot", "rigRoot", "retainedParent"]:
        require(isinstance(b[field], str) and b[field].strip(), field + " must be a name")
    require(b["mainRoot"] != b["hitRoot"], "Main and hit roots must differ")
    names(b["removeNodes"], "removeNodes")
    require(isinstance(b["meshes"], list) and len(b["meshes"]) == 4, "Expected four head mesh roles")
    require(isinstance(b["materialDefinitions"], list) and b["materialDefinitions"], "No material definitions")
    ids, outputs = [], []
    for mat in b["materialDefinitions"]:
        fields = ["id", "source", "name", "outputName", "clearTextures", "textures", "transparent"]
        keys(mat, fields, fields, "material")
        require(mat["source"] in ["template", "donor"], "Unknown material source")
        require(all(isinstance(mat[k], str) and mat[k].strip() for k in ["id", "name", "outputName"]), "Invalid material name/id")
        require(isinstance(mat["clearTextures"], bool) and isinstance(mat["transparent"], bool), "Material flags must be booleans")
        require(isinstance(mat["textures"], dict), "textures must be a property/path object")
        require(not mat["transparent"] or not mat["textures"], "Transparent material cannot also assign ordinary textures")
        for prop, value in mat["textures"].items():
            require(isinstance(prop, str) and prop, "Empty texture property")
            mat["textures"][prop] = path(value, base)
        ids.append(mat["id"])
        outputs.append(mat["outputName"])
    names(ids, "material ids", empty=False)
    names(outputs, "output material names", empty=False)
    roles, sources, targets = [], [], []
    for mesh in b["meshes"]:
        required = ["role", "source", "target", "materials", "morphGroups", "expectedChannels", "zeroChannels"]
        keys(mesh, required + ["expectedVertices"], required, "mesh")
        for field in ["role", "source", "target"]:
            require(isinstance(mesh[field], str) and mesh[field].strip(), "Empty mesh " + field)
        require(isinstance(mesh["materials"], list) and mesh["materials"], "Mesh needs ordered materials")
        for slot in mesh["materials"]:
            keys(slot, ["source", "target"], ["source", "target"], "material slot")
            require(isinstance(slot["source"], str) and slot["source"], "Missing source slot name")
            require(slot["target"] in ids, "Unknown target material id: " + str(slot["target"]))
        names(mesh["morphGroups"], "morphGroups")
        names(mesh["zeroChannels"], "zeroChannels")
        require(type(mesh["expectedChannels"]) is int and mesh["expectedChannels"] >= 0, "Invalid expectedChannels")
        require(bool(mesh["morphGroups"]) == bool(mesh["expectedChannels"]), "Morph groups/count disagree")
        require(len(mesh["zeroChannels"]) <= mesh["expectedChannels"], "Too many zero channels")
        if "expectedVertices" in mesh:
            require(type(mesh["expectedVertices"]) is int and mesh["expectedVertices"] > 0, "Invalid expectedVertices")
        roles.append(mesh["role"]); sources.append(mesh["source"]); targets.append(mesh["target"])
    require(set(roles) == {"face", "brow", "pupil_left", "pupil_right"}, "Unknown/missing mesh role")
    # Workspace groups are resolved by source mesh and group name. Companion
    # pupils intentionally share eye_face with Face; only per-mesh duplicates
    # are invalid (checked above).
    names(sources, "source meshes"); names(targets, "target nodes")
    face = next(m for m in b["meshes"] if m["role"] == "face")
    hit = b["hit"]
    keys(hit, ["source", "target", "material"], ["source", "target", "material"], "hit")
    require(hit["source"] == face["source"] and hit["material"] in ids, "Hit must use declared Face mesh and material")
    require(isinstance(hit["target"], str) and hit["target"], "Missing hit target")
    protected = set(targets + [b["mainRoot"], b["retainedParent"]])
    require(not protected.intersection(b["removeNodes"]), "Cannot remove protected parent/target node")
    if check_files:
        files = list(job["inputs"].values()) + [job["tools"]["blender"]]
        files += [str(Path(job["tools"]["sb3Root"]) / "SB3UtilityScript.exe")]
        files += [v for m in b["materialDefinitions"] for v in m["textures"].values()]
        for filename in files:
            require(Path(filename).is_file(), "Input missing: " + filename)
    return job


def plan(job):
    return {"status": "PLANNED_NOT_EXECUTED", "name": job["name"], "steps": STEPS,
            "inputs": job["inputs"], "materials": job["backend"]["materialDefinitions"],
            "bundle": str(Path(job["output"]["directory"]) / "abdata" / job["output"]["bundleName"]),
            "retainedParent": job["backend"]["retainedParent"], "removeNodes": job["backend"]["removeNodes"],
            "meshes": job["backend"]["meshes"]}


def dump(filename, value):
    filename.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def quote(value):
    value = str(value).replace("\\", "/")
    require(not any(c in value for c in '\"\r\n'), "Unsafe SB3 string")
    return '"' + value + '"'


def run(command, logfile, cwd=None):
    result = subprocess.run([str(x) for x in command], cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    logfile.write_text(result.stdout.decode("mbcs" if os.name == "nt" else "utf-8", errors="replace"), encoding="utf-8")
    require(result.returncode == 0, f"Command failed ({result.returncode}); see {logfile}")


def build(job):
    output = Path(job["output"]["directory"])
    require(not output.exists(), "Refusing existing output directory: " + str(output))
    output.mkdir(parents=True, exist_ok=False)
    (output / "abdata").mkdir()
    resolved = output / "resolved-job.json"
    dump(resolved, job)
    result = {"schema": "kkchara.head-sb3-result.v2", "name": job["name"], "status": "RUNNING", "steps": []}
    step = "compile_plugin"
    try:
        sb3 = Path(job["tools"]["sb3Root"])
        run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", ROOT / "build_plugin.ps1", "-Sb3Root", sb3], output / "compile.log")
        result["steps"].append({"step": step, "status": "DONE"})
        step = "read_fbx_transforms"
        transforms = output / "fbx-mesh-transforms.json"
        run([job["tools"]["blender"], "--background", "--factory-startup", "--python", ROOT / "read_job_transforms.py", "--", resolved, transforms], output / "transform.log")
        require(transforms.is_file(), "No transform report; see transform.log")
        result["steps"].append({"step": step, "status": "DONE"})
        step = "build_and_save"
        legacy = ROOT.parent / "KKCharaHeadSb3BuilderV001" / "KKCharaHeadSb3V001.dll"
        header = '\n'.join(['LoadPlugin(PluginDirectory+"UnityPlugin.dll")',
                            'LoadPlugin(PluginDirectory+"SB3UtilityPlugins.dll")',
                            'LoadPlugin(PluginDirectory+"SB3UtilityFBX.dll")',
                            f'LoadPlugin({quote(legacy)})', f'LoadPlugin({quote(ROOT / "HeadBuildJobV002.dll")})'])
        bundle = output / "abdata" / job["output"]["bundleName"]
        script = output / "build.sb3.txt"
        script.write_text(header + f'''
stock=OpenUnity3d(path={quote(job["inputs"]["template"])})
donor=OpenUnity3d(path={quote(job["inputs"]["materialDonor"])})
fbx=ImportFbx(path={quote(job["inputs"]["fbx"])},averageNormals=False,negateQuaternionFlips=False,forceTypeSampled=False)
workspace=ImportedEditor(fbx)
BuildHeadJobV002(parser=stock,materialDonor=donor,workspace=workspace,jobPath={quote(resolved)},transformPath={quote(transforms)},reportPath={quote(output / "build-report.json")})
SaveHeadV001(parser=stock,path={quote(bundle)})
''', encoding="utf-8")
        run([sb3 / "SB3UtilityScript.exe", script], output / "build.log", sb3)
        require(bundle.is_file() and (output / "build-report.json").is_file(), "SB3 did not finish saving; see build.log")
        result["steps"].append({"step": step, "status": "DONE"})
        step = "fresh_reopen"
        auditfile = output / "reopened-audit.json"
        script = output / "reopen.sb3.txt"
        script.write_text(header + f'\nresult=OpenUnity3d(path={quote(bundle)})\nAuditHeadJobV002(parser=result,jobPath={quote(resolved)},reportPath={quote(auditfile)})\n', encoding="utf-8")
        run([sb3 / "SB3UtilityScript.exe", script], output / "reopen.log", sb3)
        require(auditfile.is_file(), "Fresh reopen did not finish; see reopen.log")
        audit = json.loads(auditfile.read_text(encoding="utf-8-sig"))
        require(audit["status"] == "PASS_OFFLINE_HEAD_JOB_V002", "Fresh reopen checks failed; see reopened-audit.json")
        result["steps"].append({"step": step, "status": "DONE"})
        result.update(status="READY_FOR_SB3_REVIEW", bundle=str(bundle), audit=str(auditfile))
    except Exception as exc:
        result.update(status="FAILED", failedStep=step, error=str(exc))
        dump(output / "build-result.json", result)
        raise
    dump(output / "build-result.json", result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["plan", "build", "apply"])
    parser.add_argument("--stage", choices=["base", "textures", "materials", "bindings", "normals", "calibration", "runtime-card", "me"], default="base",
                        help="Run one stage only; default: original base construction")
    parser.add_argument("--job", required=True, type=Path)
    parser.add_argument("--output-dir", help="Use a new output directory, relative to the current shell")
    parser.add_argument("--versioned", action="store_true", help="Use numbered runtime-card delivery")
    args = parser.parse_args()
    try:
        require(not args.versioned or args.stage == "runtime-card", "--versioned requires the runtime-card stage")
        require(args.command != "apply" or args.stage == "me", "apply is only supported for the explicit ME stage")
        require(args.stage != "me" or args.command in ("plan", "apply"), "ME stage uses plan or apply; runtime-card build saves an offline card")
        if args.stage in ("normals", "calibration", "runtime-card", "me"):
            import importlib
            module = importlib.import_module({"normals":"normals_stage", "calibration":"calibration_stage", "runtime-card":"runtime_profile", "me":"runtime_profile"}[args.stage])
            job = (module.load_job(args.job, args.output_dir, versioned=True) if args.versioned
                   else module.load_job(args.job, args.output_dir))
            if args.stage == "me" and args.command == "plan":
                require("live" in job, "ME plan requires live controller identity")
                result = dict(status="PLANNED_NOT_EXECUTED", appearance=job["appearance"], live=job["live"],
                              geometryApplied=False, cardSaved=False, liveApplied=False)
            elif args.command == "apply":
                from head_me import apply
                result = apply(job)
            else:
                result = module.plan(job) if args.command == "plan" else module.build(job)
        elif args.stage == "base":
            job = load_job(args.job, args.output_dir)
            result = plan(job) if args.command == "plan" else build(job)
        elif args.stage == "textures":
            import texture_stage
            job = texture_stage.load_job(args.job, args.output_dir)
            result = texture_stage.plan(job) if args.command == "plan" else texture_stage.build(job)
        else:
            from head_extensions import load_extension_job, plan_extension, build_extension
            job = load_extension_job(args.stage, args.job, args.output_dir)
            result = plan_extension(args.stage, job) if args.command == "plan" else build_extension(args.stage, job)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (ValueError, OSError, KeyError, TypeError) as exc:
        print("HEAD_JOB_FAILED: " + str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
