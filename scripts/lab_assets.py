"""Resolve a Blender draft's asset requests in a trusted thePlotMargins3D checkout."""
import argparse
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import reflib

KINDS = {"props", "sets", "cast", "effects"}


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,99}", value):
        raise ValueError("Unsafe asset or library ID")
    return value


def safe(root, *parts):
    path = root.joinpath(*parts)
    if path.resolve() != path or not path.is_relative_to(root):
        raise ValueError(f"Unsafe asset path {path}")
    return path


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def existing(folder, kind, name):
    versions = [p for p in folder.glob("v*") if re.fullmatch("v[0-9]+", p.name)]
    if not versions:
        return None
    version = max(versions, key=lambda p: int(p.name[1:]))
    info = safe(folder, version.name, "actor.json" if kind == "cast" else "asset.json")
    blend = safe(folder, version.name, name + ".blend")
    if (not info.is_file() or not blend.is_file() or not blend.stat().st_size
            or read(info).get("file") != blend.name or not read(info).get("collection")):
        raise ValueError(f"Incomplete asset {version}. Repair before building.")
    proof = safe(folder, version.name, "laboratory.json")
    if proof.exists() and read(proof)["blend_sha256"] != reflib.sha256_file(blend):
        raise ValueError(f"Changed asset {blend}. Review the existing version.")
    return blend


def resolve(root, library, request):
    kind, name = request["kind"], identifier(request["id"])
    if kind not in KINDS:
        raise ValueError("Unknown asset kind")
    base = safe(root, "creative_model", library)
    for key in [name, *map(identifier, request.get("aliases", []))]:
        found = existing(safe(base, kind, key), kind, key)
        if found:
            return "reuse", found, None
    if request.get("shared_glb"):
        key = identifier(request["shared_glb"])
        glb = safe(root, "assets", "models", key, key + ".glb")
        if glb.is_file() and glb.stat().st_size:
            return "shared-source", glb, None
    spec = safe(base, kind, kind + ".json")
    field = "actors" if kind == "cast" else "props"
    records = read(spec)[field] if spec.exists() else []
    matches = [r for r in records if r["id"] == name]
    if len(matches) > 1:
        raise ValueError(f"Ambiguous definition {name}")
    recipe = matches[0] if matches else request.get("recipe")
    if not recipe:
        return "unresolved", None, None
    if recipe["id"] != name or (kind != "cast" and not recipe.get("parts")):
        raise ValueError("Invalid recipe")
    return ("build-existing" if matches else "build-new"), None, recipe


def build(root, library, request, recipe, blender):
    kind, name = request["kind"], request["id"]
    base = safe(root, "creative_model", library)
    builder = "build_box_actor.py" if kind == "cast" else "build_box_prop.py"
    script = safe(root, "pipeline", "blender", builder)
    folder = safe(base, kind, name)
    with tempfile.TemporaryDirectory(dir=root / ".locks") as tmp:
        stage = Path(tmp)
        for source in ("model.json", "props/props.json"):
            original = safe(base, source)
            if original.is_file():
                (stage / source).parent.mkdir(exist_ok=True)
                shutil.copyfile(original, stage / source)
        # Keep the model's prop library available for nested references.
        spec = stage / "request" / "spec.json"
        spec.parent.mkdir()
        spec.write_text(json.dumps({"actors" if kind == "cast" else "props": [recipe]}))
        out = stage / "built"
        def native(path):
            if str(blender).lower().endswith(".exe") and shutil.which("wslpath"):
                return subprocess.check_output(["wslpath", "-w", str(path)], text=True).strip()
            return str(path)
        subprocess.run([blender, "-b", "--factory-startup", "--disable-autoexec",
                        "--python-exit-code", "1", "-P", native(script), "--",
                        native(spec), native(out), "build", name], check=True)
        result = existing(out / name, kind, name)
        if not result:
            raise ValueError("Builder produced no asset")
        (result.parent / "laboratory.json").write_text(json.dumps({
            "recipe": recipe, "builder_sha256": reflib.sha256_file(script),
            "blend_sha256": reflib.sha256_file(result)}, indent=2))
        folder.mkdir(parents=True, exist_ok=True)
        if any(folder.glob("v[0-9]*")):
            raise ValueError("Library changed during build")
        result.parent.rename(folder / "v1")
    return existing(folder, kind, name)


def run(root, plan, apply=False, blender="blender"):
    root = root.resolve(strict=True)
    library = identifier(plan["library"])
    safe(root, ".locks")
    if not safe(root, "creative_model", library, "model.json").is_file():
        raise ValueError("Select an existing model library")
    keys = [(r["kind"], identifier(r["id"])) for r in plan["requests"]]
    if len(set(keys)) != len(keys):
        raise ValueError("Duplicate request")
    with reflib.Lock(root, "laboratory-assets"):
        rows = [(r, *resolve(root, library, r)) for r in plan["requests"]]
        if apply and any(action == "unresolved" for _, action, _, _ in rows):
            raise ValueError("Supply missing recipes before applying")
        report = []
        for request, action, path, recipe in rows:
            if apply and recipe:
                action, path, recipe = resolve(root, library, request)
                if recipe:
                    path = build(root, library, request, recipe, blender)
            report.append(dict(id=request["id"], kind=request["kind"], action=action,
                               path=str(path.relative_to(root)) if path else None))
        return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", required=True, type=Path)
    parser.add_argument("--plan", required=True, type=Path)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--blender", default="blender")
    args = parser.parse_args()
    print(json.dumps(run(args.target, read(args.plan), args.apply, args.blender), indent=2))
