"""AgentCAD CLI.

  python -m agentcad validate spec.json
  python -m agentcad build spec.json -o out/
  python -m agentcad photo-check reference.json

Exit codes: 0 = ok (warnings allowed), 2 = validation errors, 1 = usage/IO.
`build` always writes report.json; it writes STL/OBJ/preview only when
there are no errors (or with --force). The report is the agent's feedback
loop: fix the named part, rebuild.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

from .analysis import analyse, mesh_stats
from .export import read_stl, write_3mf, write_obj, write_stl
from .geometry import build_mesh, expand_parts
from .preview import preview_metadata, write_preview_svg
from .spec import photo_scale_summary, validate_photo_reference, validate_spec
from .templates import get_template, list_templates


def _load_json(path: str):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _has_errors(issues: list[dict]) -> bool:
    return any(i["severity"] == "error" for i in issues)


def build_report(spec: dict) -> tuple[dict, object | None]:
    """Validate + build in memory. Returns (report, mesh_or_None)."""
    issues = validate_spec(spec)
    report: dict = {
        "name": spec.get("name", "unnamed") if isinstance(spec, dict) else "unnamed",
        "ok": False,
        "issues": issues,
    }
    if _has_errors(issues):
        return report, None
    # Photo measurements can supply expected dimensions when the spec
    # does not state them directly.
    if isinstance(spec.get("reference"), dict):
        summary = photo_scale_summary(spec["reference"])
        report["reference"] = summary
        if not spec.get("expected_dimensions_mm") \
                and summary["expected_dimensions_mm"]:
            spec = {**spec,
                    "expected_dimensions_mm": summary["expected_dimensions_mm"]}
    mesh, method = build_mesh(spec["parts"], spec.get("resolution_mm"))
    # Analyse the expanded part list so repeat copies are counted too.
    effective = {**spec, "parts": expand_parts(spec["parts"])}
    stats, analysis_issues = analyse(effective, mesh, method)
    issues.extend(analysis_issues)
    report["stats"] = stats
    report["preview"] = preview_metadata(mesh)
    report["ok"] = not _has_errors(issues)
    return report, mesh


def cmd_validate(args) -> int:
    spec = _load_json(args.spec)
    issues = validate_spec(spec)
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
    report, mesh = build_report(spec)
    os.makedirs(args.out, exist_ok=True)
    name = str(report["name"]).replace("/", "_") or "model"
    written = []
    if mesh is not None and (report["ok"] or args.force):
        target = spec.get("target", "print") if isinstance(spec, dict) else "print"
        stl = os.path.join(args.out, f"{name}.stl")
        obj = os.path.join(args.out, f"{name}.obj")
        mf = os.path.join(args.out, f"{name}.3mf")
        svg = os.path.join(args.out, f"{name}-preview.svg")
        write_stl(mesh, stl, target, name)
        write_obj(mesh, obj, target, name)
        write_3mf(mesh, mf, target, name)
        write_preview_svg(mesh, svg, name)
        written = [stl, obj, mf, svg]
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="agentcad", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("validate", help="check a model spec, no build")
    p.add_argument("spec")
    p.set_defaults(func=cmd_validate)
    p = sub.add_parser("build", help="validate, build, export STL/OBJ/preview")
    p.add_argument("spec")
    p.add_argument("-o", "--out", default="out")
    p.add_argument("--force", action="store_true",
                   help="export even when checks fail (report still says ok=false)")
    p.set_defaults(func=cmd_build)
    p = sub.add_parser("photo-check", help="check a photo reference file")
    p.add_argument("reference")
    p.set_defaults(func=cmd_photo_check)
    p = sub.add_parser("templates",
                       help="list starter specs, or print one to edit")
    p.add_argument("name", nargs="?", default=None)
    p.set_defaults(func=cmd_templates)
    p = sub.add_parser("inspect",
                       help="check an existing STL file (size, watertight)")
    p.add_argument("stl")
    p.set_defaults(func=cmd_inspect)
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
