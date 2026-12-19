"""Self-test against the Bambu Studio installed on this PC.

    py selftest.py [printer]          default printer: "Bambu Lab H2S 0.4 nozzle"

Writes into Documents\\Bambu Connector\\selftest and prints a PASS/FAIL report.
"""
import json
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "bambu-studio"))
from bambu_connector import core, project  # noqa: E402

printer = sys.argv[1] if len(sys.argv) > 1 else "Bambu Lab H2S 0.4 nozzle"
out_dir = Path.home() / "Documents" / "Bambu Connector" / "selftest"
out_dir.mkdir(parents=True, exist_ok=True)
report = {"printer": printer}
ok = True


def check(name, cond, detail=""):
    global ok
    ok = ok and bool(cond)
    report.setdefault("checks", []).append(("PASS " if cond else "FAIL ") + name + (f": {detail}" if detail else ""))


studio = core.Studio.locate()
report["studio"] = studio.info()
check("Bambu Studio exe found", studio.exe and studio.exe.exists(), str(studio.exe))
check("BBL profiles found", studio.profile_dirs, ", ".join(map(str, studio.profile_dirs)))

prof = core.Profiles(studio)
recipe = core.resolve_recipe(prof, core.load_recipe("strong_part"), printer)
check("recipe resolves", recipe["process_base"], f'{recipe["process_base"]} + {recipe["filament_base"]}')

preset, warnings = core.make_user_preset(prof, "process", recipe["process_name"], recipe["process_base"],
                                         recipe["process_overrides"])
pfile = core.write_user_preset(preset, out_dir)
check("preset file written", pfile.is_file(), str(pfile))

root = Path(recipe["_root"])
models = [str(root / m) for m in recipe["models"]]
for slice_it in (False, True):
    tag = "sliced" if slice_it else "project"
    target = out_dir / f"strong_part_{tag}.3mf"
    if target.exists():
        target.unlink()
    res = core.build_project(prof, models, printer, recipe["process_base"], recipe["filament_base"], str(target),
                             process_overrides=recipe["process_overrides"], process_name=recipe["process_name"],
                             slice_plates=slice_it, bed_type="Textured PEI Plate")
    report[f"cli_{tag}"] = {k: res.get(k) for k in ("returncode", "cli_result", "stderr_tail", "command")}
    check(f"CLI {tag} 3mf written", res["ok"], f'rc={res["returncode"]}')
    if target.is_file():
        with zipfile.ZipFile(target) as z:
            names = z.namelist()
            cfg = json.loads(z.read("Metadata/project_settings.config")) if "Metadata/project_settings.config" in names else {}
            model_xml = z.read("3D/3dmodel.model").decode("utf-8", "replace") if "3D/3dmodel.model" in names else ""
        check(f"{tag}: written by Bambu Studio", "BambuStudio-" in model_xml)
        check(f"{tag}: process preset is ours", cfg.get("print_settings_id") == recipe["process_name"],
              str(cfg.get("print_settings_id")))
        check(f"{tag}: printer", cfg.get("printer_settings_id") == printer, str(cfg.get("printer_settings_id")))
        check(f"{tag}: filament", recipe["filament_base"] in (cfg.get("filament_settings_id") or []),
              str(cfg.get("filament_settings_id")))
        check(f"{tag}: wall_loops 4", str(cfg.get("wall_loops")) == "4", str(cfg.get("wall_loops")))
        check(f"{tag}: infill 40% gyroid", cfg.get("sparse_infill_density") == "40%" and
              cfg.get("sparse_infill_pattern") == "gyroid")
        if target.is_file():
            kept = project.read_settings(target)["changed_from_presets"]["process"]
            check(f"{tag}: Bambu Studio will keep the overrides", set(recipe["process_overrides"]) <= set(kept),
                  ",".join(kept))
        if not slice_it and target.is_file():
            import shutil
            copy = out_dir / "livetest_copy.3mf"
            shutil.copy2(target, copy)
            project.update_settings(copy, {"wall_loops": 5}, {"1": {"nozzle_temperature": 225}}, backup=False)
            after = project.read_settings(copy, ["wall_loops", "nozzle_temperature"])
            check("live edit: wall_loops 5 + nozzle 225 written",
                  after["values"]["wall_loops"] == "5" and "225" in after["values"]["nozzle_temperature"],
                  str(after["values"]))
        if slice_it:
            check("sliced: plate gcode present", any(n.endswith(".gcode") for n in names))

report["result"] = "PASS" if ok else "FAIL"
print(json.dumps(report, indent=2))
(out_dir / "selftest_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
sys.exit(0 if ok else 1)
