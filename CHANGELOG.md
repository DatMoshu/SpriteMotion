# Changelog

## 0.2.0 (unreleased, tag is the maintainer's step)

### Documentation
- README reorganized: how it works, components, quick start, documentation map, repository layout, development and
  credits. Setup now points at the vendored body: `pipeline.py setup --source third_party/UO_Model3D_v13`.

### Starter equipment and binding
- New pack options: `bind: canonical` (the UO model's own binder), `bind_part`, `space: target` (items modelled on the UO
  rest pose) and `place: canonical` (held items). The starter outfit uses them; cloak swing, robe leg push and grips now
  match the model.
- The starter clothing, armour, hair, sword and round shield are new CC0 pieces made for the UO body; a cap is added.
  `starter-sword.glb` and `starter-shield.glb` are replaced by `traveller-sword.glb` and `traveller-shield.glb`.
- Clothing covers skin across the neighbouring joint too, so a bent shoulder no longer shows bare patches through a shirt.
  Pinholes (up to 24 sprite pixels of covered skin with cloth all round) are closed.
- The starter cloak hangs from the neck between the arms. The old one lay over the shoulders and was cut into patches.
- Fit Lab: the 3D view hides the body under the whole outfit, not only under the edited slot.
- Content Studio: **Build item** did nothing, because the browser rejected the default scale. Any scale, turn or offset
  within the limits is accepted now.
- Pack parts can set `outline`; thin blades keep their colour instead of turning black.
- Small-hole filling and crumb removal in the sprite clean-up are on again (they were set to 0).
- Item reviews show the model's rendered body when there are no original client frames.

### Wardrobe
- `launchers/editor/wardrobe` opens a folder of `.glb` or Granny `.grn` models: browse, equip on the moving character,
  resolve slot conflicts, adjust, save and reopen the outfit, export sprites.
- Pack options `conform`, `girth` and bone `scale`/`offset` fit clothes made for another body to the UO body.

### Whole-outfit render
- `add` registers a new item in one command; `preview` shows it on the posed body in seconds and warns about units and
  position; `export` writes native frames, a sheet, a GIF and a lossless APNG. `build` runs in parallel and resumes.
- Layers are stacked in the client's draw order for each facing (`draw_order` in the equipment document). Before, the
  cloak was drawn first for every facing.
- Animations use the client's 80 ms delay, one palette per GIF and a tinted body, rendered once per model.
- `composite` accepts UO layer slot names (the CC0 starter) as well as pack slot names, in client draw order.
- `body` writes to `DIR/body/body` again (the renderer joins its output folder and layer name as a string).

### Package
- JSON schemas ship as package data (`spritemotion.schemas`) with `version()`, `path()` and `load_file()`. The package
  has no required dependencies; numpy and Pillow are the `imaging` extra (#23).
- Fit rules live in the package: `spritemotion.fit_rules` (Python) and `spritemotion/web/fit-rules.mjs` (JavaScript),
  one source each, with a parity test. `tools/fit-lab/fit_rules.py` is a shim that also works inside Blender (#28).

### Transfer artifact
- New schema `spritemotion.transfer-artifact` v1 and a stdlib-only reader, `spritemotion.transfer` (#24). It rejects
  absolute and `..` paths, missing files, sha256 mismatches and a wrong mirror map; it resolves mirrored facings 5-7 and
  gives `centre = (128 - left, 192 - bottom)`. A synthetic fixture is committed under `tests/fixtures/transfer/`.
- `tools/transfer-export/run.py` turns a finished `tools/uo-content` job into a transfer artifact and fails unless the
  reader accepts the result (#25).

### Fit Lab
- The poke metric models the 1 cm holdout margin, the push-out upper bound and the occlusion modes; push-out is decided
  from the mapping part's `studio_part`, as the renderer does (#21, SM-16a).
- DirectorDeck restyle, a facing ring that matches the screen, and a 2x2 3D view (#19).
- Whole-outfit view: Keep visible holds a slot's selected item in the 3D view while another slot is fitted; Show
  outfit, Wear set and Clear outfit manage the kept slots, and Measure outfit makes body hiding and Measure slot count
  the kept items. It is view state only (no history step, no autosave, no change to saved fits), remembered per
  browser and pack; its document is the schema `spritemotion.fit-lab-view` v1 in the package (#20).
- Robustness fixes for issues #5-#11 (#18): VD offsets are bounded in `vdtool`/`uo_vd_writer`, outfit-lab `vd.py` clips
  runs, `vdtool` prints usage on bad arguments, `jsonio` writes are atomic, `restore()` compares sha256, annotation
  errors are narrowed and warn, and the studio skips an unreadable job status.
- Issue #12 (portability) fixed (#18, #30): the `region_fonts` font fallback, one `find_blender` discovery shared by
  the tools, and no hardcoded Windows paths (the hardcoded-path test matches backslash and slash).

### Local servers (security)
- Content Studio, Fit Lab and the live pose editor bind to the loopback interface only and check `Host` and `Origin`
  on every GET, HEAD and POST (blocks DNS rebinding and cross-site requests). Studio and the pose editor share one
  guard, `common/local_guard.py`; Fit Lab has the same rule.
- A POST needs a local `Origin` (pose editor) and a JSON body; the pose editor caps the body size. No server lists a
  directory, and static files are served only from the tool's own folders. Studio gained `HEAD` with the same check.
- `SECURITY.md` lists every local server, how to report a vulnerability, and the two features that take a path from the
  request on purpose (Fit Lab `/api/assets`, Studio `/api/stage`; trusted local user) (#4).
- Failed client staging and failed rebuilds now remove their half-written output folder, so a retry works; the Fit Lab
  render index ignores patch-only jobs.
- The franchise-named outfit-lab examples are now generic: `mario-lab`/`spartan-lab` became `overalls-lab` and
  `plate-armor-lab` (launchers, `build_overalls.py`, `build_plate_armor.py`, tests), and the `lightsaber` item is
  `energy blade`. Rerun the renamed launchers and scripts; the old names are gone.

### Canonical body
- Vendors Levy's UO_Model3D at upstream e9544f6 (was 3eaae69): 54-bone symmetric rig (no twist, toe, skirt or cloak
  chains), action 17 arm fix, narrower shoulders. `blender_build.py` checks the bones it needs by name instead of a bone
  count. Mappings use `foot.L/R` where they used `toe.L/R` (#27). Client data is not vendored.
- Vendors UO_Model3D at upstream b212cee (v13.5, was e9544f6): the cloth simulation pins the cloth to the moving
  target (it stayed on the first pose), fabric presets, adaptive item render, pose keys re-fitted for natural motion.
  `pipeline.py setup` copies `bpy_compat.py` and checks `README.md` (upstream dropped `README_EN.md`).

### Launchers
- Every `.bat` has a one-sentence description, calls `_shared/common.bat` and has a `.sh` twin; new `dev/` launchers
  for the gates (#26).

### Upgrading from 0.1.0
- A saved fit or mapping that targets `toe.*`, `upper_arm_twist.*` or `forearm_twist.*` must point at `foot.*` and the
  main arm bones. Rebuild items on the new body.
- Schemas moved from the repo-root `schemas/` to `common/schemas/`; load them with `spritemotion.schemas`.
