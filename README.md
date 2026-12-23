# Blender props from code

Python scripts that build 3D props in Blender for *Anarchy Intelligence*, a first-person horror game by First Hour Games.

| Script | Lines | Builds |
|---|---|---|
| `strip_mallv1.py` | 1,506 | "Cicely Plaza", an abandoned strip mall |
| `Trailhead_Information_Stand_Blender.py` | 174 | an information stand with a brochure pocket |
| `Trailhead_Kiosk_Blank_Map.py` | 233 | a kiosk with a blank map panel |
| `Trailhead_Kiosk_Textured_Blank_Map.py` | 275 | the same idea with procedural wood and roof materials |

## Run it

Open a script in Blender's **Scripting** workspace and press Run. The scripts clear the current scene first, so start from an empty file.

```bash
blender -b -P strip_mallv1.py
```

## How the strip mall works

- `SITE_STATE` picks `open`, `abandoned` or `construction`.
- `SEED` changes the scatter of rubble, glass and graffiti.
- `TENANTS` lists each shop's sign, width and colors.
- Everything merges into one object per material, which keeps draw calls low.
- 1 Blender unit is 1 meter, so it drops into Godot at the right size.

The pit goes below ground, so lower the terrain under the lot in the game.

## Also modeled by hand

Factory, gas station with interior, hospital, abandoned mall, welcome center, flashlight with baked textures, map stand, brochure and trees. Those `.blend` files are about 400 MB, so they aren't in this repo.
