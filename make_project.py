"""Build a recipe's project and open it in Bambu Studio, without Claude:

    py make_project.py [recipe_id] [printer]
    defaults: strong_part, "Bambu Lab H2S 0.4 nozzle"  (Textured PEI Plate)
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "bambu-studio"))
from bambu_connector import core  # noqa: E402

recipe_id = sys.argv[1] if len(sys.argv) > 1 else "strong_part"
printer = sys.argv[2] if len(sys.argv) > 2 else "Bambu Lab H2S 0.4 nozzle"
out_dir = Path.home() / "Documents" / "Bambu Connector" / recipe_id
out_dir.mkdir(parents=True, exist_ok=True)

prof = core.Profiles(core.Studio.locate())
r, res = core.run_recipe(prof, recipe_id, printer, out_dir)
target = res["output_3mf"]
print(json.dumps({k: res.get(k) for k in ("ok", "returncode", "output_3mf", "warnings", "stderr_tail")}, indent=2))
if not res["ok"]:
    sys.exit(1)
fil = r.get("filament_list") or [r["filament_base"]]
print(f"Printer {printer} | process {r['process_name']} | filaments {fil} | Textured PEI Plate")
print(core.open_in_studio(prof.studio, str(target)))
