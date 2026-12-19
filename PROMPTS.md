# Prompts for the Bambu Studio connector (Claude Desktop)

Paste into Claude Desktop after the connector is installed (it shows up as "bambu-studio" under tools).

**Recipe, full job**
> Use the bambu-studio connector. Apply the strong_part recipe for "Bambu Lab H2S 0.4 nozzle" with Bambu PLA Basic,
> build the project on a Textured PEI Plate, then open it in Bambu Studio. Tell me which settings
> changed from Bambu's defaults and any warnings.

**Just add the preset to Bambu Studio** (close Bambu Studio first)
> Use the bambu-studio connector to install the strong_part process preset for "Bambu Lab H2S 0.4 nozzle" into my
> Bambu Studio user presets.

**Any other part**
> Use the bambu-studio connector. For "Bambu Lab H2S 0.4 nozzle" and Bambu PLA Basic, make a process preset named
> "<name>" based on 0.20mm Standard with <your changes, e.g. 4 walls, 30% gyroid infill, no supports>, then build a
> project from <path to STL> and open it in Bambu Studio. Check every setting key exists in the base preset first.

**Check what's available**
> Use the bambu-studio connector to show where Bambu Studio is installed and list the process presets for my H2S.

**Change a project while Bambu Studio is open**
> Use the bambu-studio connector. What's open in Bambu Studio? For that project, show me the settings that differ
> from its presets, then change it to 5 walls and 25% gyroid infill and reopen it.

**Change one filament in a multi-colour project**
> Use the bambu-studio connector to set filament 2 of the open project to 250 °C nozzle temperature.
