"""AgentCAD CLI.

  python -m agentcad_forge capabilities
  python -m agentcad_forge validate spec.json
  python -m agentcad_forge build spec.json -o out/
  python -m agentcad_forge inspect model.stl
  python -m agentcad_forge photo-check reference.json
  python -m agentcad_forge templates [name]
  python -m agentcad_forge mcp
  python -m agentcad_forge serve --port 8765

Exit codes: 0 = ok (warnings allowed), 2 = validation errors,
1 = usage or file error. `build` always writes report.json. It writes
model files only when there are no errors, or with --force. The report
is the agent's feedback loop: fix the named part, rebuild.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

from .analysis import analyse, mesh_stats
from .capabilities import capabilities
from .export import read_stl, write_3mf, write_glb, write_obj_with_materials, \
    write_ply, write_stl
from .geometry import build_mesh, expand_parts
from .preview import preview_metadata, write_preview_svg
from .spec import FORMATS, photo_scale_summary, prepare_spec, \
    validate_photo_reference, validate_spec
from .templates import get_template, list_templates


def _load_json(path: str):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _has_errors(issues: list[dict]) -> bool:
    return any(i["severity"] == "error" for i in issues)


def build_report(spec: dict, base_dir: str | None = None
                 ) -> tuple[dict, object | None]:
    """Prepare, validate, and build in memory.

    Returns (report, mesh_or_None). The report carries the issues, the
    stats, a per-part table, and text previews an agent can read.
    """
    prepared, issues = prepare_spec(spec, base_dir=base_dir)
    report: dict = {
        "name": prepared.get("name", "unnamed")
        if isinstance(prepared, dict) else "unnamed",
        "ok": False,
        "issues": issues,
    }
    if not isinstance(prepared, dict):
        report["issues"] = issues + validate_spec(prepared)
        return report, None
    if prepared.get("parameters"):
        report["parameters"] = prepared["parameters"]
    if prepared.get("_bom"):
        report["assembly"] = prepared["_bom"]
    issues.extend(validate_spec(prepared))
    if _has_errors(issues):
        return report, None
    spec = prepared
    # Photo measurements can supply expected dimensions when the spec
    # does not state them directly.
    if isinstance(spec.get("reference"), dict):
        summary = photo_scale_summary(spec["reference"])
        report["reference"] = summary
        if not spec.get("expected_dimensions_mm") \
                and summary["expected_dimensions_mm"]:
            spec = {**spec,
                    "expected_dimensions_mm":
                        summary["expected_dimensions_mm"]}
    try:
        mesh, method = build_mesh(spec["parts"],
                                  spec.get("resolution_mm"))
    except Exception as exc:
        issues.append({
            "code": "BUILD_FAILED", "severity": "error",
            "path": "$.parts", "message": str(exc),
            "fix": "check the part named in the message; imported "
                   "mesh files must exist and be STL, OBJ, or "
                   "ASCII PLY"})
        return report, None
    # Analyse the expanded part list so repeat copies are counted too.
    effective = {**spec, "parts": expand_parts(spec["parts"])}
    stats, analysis_issues = analyse(effective, mesh, method)
    issues.extend(analysis_issues)
    report["stats"] = stats
    report["preview"] = preview_metadata(mesh)
    report["ok"] = not _has_errors(issues)
    return report, mesh


def default_formats(spec: dict) -> list[str]:
    if isinstance(spec, dict) and spec.get("formats"):
        return list(spec["formats"])
    if isinstance(spec, dict) and spec.get("target") == "game":
        return ["glb", "obj", "ply"]
    return ["stl", "obj", "3mf"]


def write_outputs(spec: dict, report: dict, mesh, out_dir: str,
                  formats: list[str] | None = None) -> list[str]:
    """Write the model files plus the preview. Returns the paths."""
    os.makedirs(out_dir, exist_ok=True)
    name = str(report["name"]).replace("/", "_") or "model"
    target = spec.get("target", "print") if isinstance(spec, dict) \
        else "print"
    chosen = formats or default_formats(spec)
    written = []
    for fmt in chosen:
        path = os.path.join(out_dir, f"{name}.{fmt}")
        if fmt == "stl":
            write_stl(mesh, path, target, name)
        elif fmt == "obj":
            mtl = write_obj_with_materials(mesh, path, target, name)
            if mtl:
                written.append(mtl)
        elif fmt == "3mf":
            write_3mf(mesh, path, target, name)
        elif fmt == "glb":
            material = spec.get("material") or {}
            write_glb(mesh, path, "game", name,
                      metallic=float(material.get("metallic", 0) or 0),
                      roughness=float(material.get("roughness", 0.6)
                                      or 0.6))
        elif fmt == "ply":
            write_ply(mesh, path, target, name)
        else:
            continue
        written.append(path)
    svg = os.path.join(out_dir, f"{name}-preview.svg")
    write_preview_svg(mesh, svg, name)
    written.append(svg)
    if isinstance(spec, dict) and spec.get("split_components") \
            and spec.get("_bom"):
        written.extend(_write_split_components(spec, out_dir, target))
    return written


def _write_split_components(spec: dict, out_dir: str,
                            target: str) -> list[str]:
    """One STL per assembly instance, for printing pieces separately."""
    groups: dict[str, list[dict]] = {}
    for part in expand_parts(spec["parts"]):
        part_name = str(part.get("name", ""))
        if "/" in part_name:
            groups.setdefault(part_name.split("/", 1)[0],
                              []).append(part)
    written = []
    for instance, parts in groups.items():
        try:
            mesh, _ = build_mesh(parts, spec.get("resolution_mm"))
        except Exception:
            continue
        path = os.path.join(
            out_dir, instance.replace("/", "_") + ".stl")
        write_stl(mesh, path, target, instance)
        written.append(path)
    return written


def cmd_capabilities(args) -> int:
    print(json.dumps(capabilities(), indent=2))
    return 0


def cmd_validate(args) -> int:
    spec = _load_json(args.spec)
    base_dir = os.path.dirname(os.path.abspath(args.spec))
    prepared, issues = prepare_spec(spec, base_dir=base_dir)
    issues = issues + validate_spec(prepared)
    print(json.dumps({"ok": not _has_errors(issues), "issues": issues},
                     indent=2))
    return 2 if _has_errors(issues) else 0


def cmd_photo_check(args) -> int:
    ref = _load_json(args.reference)
    issues = validate_photo_reference(ref)
    out = {"ok": not _has_errors(issues), "issues": issues}
    if isinstance(ref, dict) and not _has_errors(issues):
        out["summary"] = photo_scale_summary(ref)
    print(json.dumps(out, indent=2))
    return 2 if _has_errors(issues) else 0


def cmd_build(args) -> int:
    spec = _load_json(args.spec)
    base_dir = os.path.dirname(os.path.abspath(args.spec))
    prepared, _ = prepare_spec(spec, base_dir=base_dir)
    report, mesh = build_report(spec, base_dir=base_dir)
    os.makedirs(args.out, exist_ok=True)
    formats = None
    if args.formats:
        formats = [f.strip() for f in args.formats.split(",") if f.strip()]
        bad = [f for f in formats if f not in FORMATS]
        if bad:
            print(json.dumps({"ok": False,
                              "error": f"unknown formats {bad}, "
                                       f"use {list(FORMATS)}"}),
                  file=sys.stderr)
            return 1
    written = []
    if mesh is not None and (report["ok"] or args.force):
        written = write_outputs(prepared, report, mesh, args.out,
                                formats)
    report["files"] = written
    report_path = os.path.join(args.out, "report.json")
    with open(report_path, "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=2)
    # Compact stdout for agents: full detail is in report.json.
    summary = {
        "ok": report["ok"],
        "name": report["name"],
        "issues": report["issues"],
        "stats": report.get("stats"),
        "files": written + [report_path],
    }
    print(json.dumps(summary, indent=2))
    return 0 if report["ok"] else 2


def cmd_templates(args) -> int:
    if args.name:
        try:
            print(json.dumps(get_template(args.name), indent=2))
        except KeyError:
            print(json.dumps(
                {"ok": False,
                 "error": f"unknown template {args.name!r}",
                 "templates": list_templates()}), file=sys.stderr)
            return 1
    else:
        print(json.dumps({"templates": list_templates()}, indent=2))
    return 0


def cmd_inspect(args) -> int:
    mesh = read_stl(args.stl)
    stats = mesh_stats(mesh)
    print(json.dumps({"ok": stats["watertight"], "file": args.stl,
                      "stats": stats}, indent=2))
    return 0 if stats["watertight"] else 2


def cmd_mcp(args) -> int:
    from .server import run_mcp

    return run_mcp()


def cmd_serve(args) -> int:
    from .server import run_http

    return run_http(port=args.port, host=args.host)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="agentcad-forge",
                                     description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("capabilities",
                       help="print everything AgentCAD can do, as JSON")
    p.set_defaults(func=cmd_capabilities)
    p = sub.add_parser("validate", help="check a model spec, no build")
    p.add_argument("spec")
    p.set_defaults(func=cmd_validate)
    p = sub.add_parser("build",
                       help="validate, build, export model files")
    p.add_argument("spec")
    p.add_argument("-o", "--out", default="out")
    p.add_argument("--formats", default=None,
                   help="comma list, e.g. stl,glb (default depends "
                        "on target)")
    p.add_argument("--force", action="store_true",
                   help="export even when checks fail (report still "
                        "says ok=false)")
    p.set_defaults(func=cmd_build)
    p = sub.add_parser("photo-check", help="check a photo reference file")
    p.add_argument("reference")
    p.set_defaults(func=cmd_photo_check)
    p = sub.add_parser("templates",
                       help="list starter specs, or print one to edit")
    p.add_argument("name", nargs="?", default=None)
    p.set_defaults(func=cmd_templates)
    p = sub.add_parser("inspect",
                       help="check an existing STL, OBJ, or PLY file")
    p.add_argument("stl")
    p.set_defaults(func=cmd_inspect)
    p = sub.add_parser("mcp", help="run the MCP tool server on stdio")
    p.set_defaults(func=cmd_mcp)
    p = sub.add_parser("serve", help="run the local HTTP JSON API")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--host", default="127.0.0.1")
    p.set_defaults(func=cmd_serve)
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}),
              file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
