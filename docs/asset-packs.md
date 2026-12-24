# Asset packs

The content studio (`tools/uo-content`) can fit parts of third-party 3D asset packs (modular outfits, helmets,
weapons) onto the UO body and export them as UO equipment. Each pack is described by one **asset-pack mapping**, a
JSON document (`schema: spritemotion.asset-pack`, `common/schemas/asset-pack.schema.json`). A mapping holds two tables:

1. **Bones → target rig.** How the pack's skeleton is fitted onto the canonical UO rig (`uo-model3d-v13`).
2. **Parts → equipment slots.** Which of the game's equipment layers each part type becomes.

The game's slots are a separate document (`schema: spritemotion.equipment-slots`). For UO it is
[`games/ultima-online/equipment/layers.json`](../games/ultima-online/equipment/layers.json): the client's Layer
enum, with whether each layer animates, the rig bones it is fitted to and the body regions it covers.

Packs are handled one at a time, 1:1: one mapping per pack, written for that pack's skeleton and part naming. Nothing
in the studio is specific to a pack. `tools/uo-content/pack_fit.py` reads the mapping, and a job selects it with
`pack_mapping` in its settings.

## Licensing: where mappings live

Most commercial packs forbid redistributing their meshes, textures and data. The mapping itself is only bone names,
part codes and our own decisions, but keep a commercial pack's mapping, its batch scripts and every output **outside
this repository**, in a local sidecar folder. The pack's files are located through the environment variable named in
`source.env`; they are never copied. `examples/asset-pack/example-modular.json` is a fictional mapping that shows the
format and is validated by the tests. A mapping placed in `games/<game>/asset-packs/` is validated with the
repository data; only put one there if its pack's licence allows it.

## Bones

`bones` lists **every** bone of the pack's skeleton:

| Field | Meaning |
|---|---|
| `role` | `root`, `deform`, `twist`, `finger`, `attach` (socket bones like a head or back attachment), `face`, `dynamic`, `ik`, `prop` (weapon sockets) |
| `target` | Target-rig bone that receives this bone's vertex weights |
| `end` | Present on **aligned** bones: the source bone at the far end of the chain (`null`: use `fit.missing_end_offset`) |
| `keep_orientation` | Aligned bone that is only moved, not rotated or scaled (spine, head: FBX bone roll is unrelated to anatomy) |
| `target_end` | Optional target bone whose head ends the aligned chain. Use a knuckle for a wrist-to-knuckle source chain, rather than a hand bone that extends to the fingertip. |
| `end_from_parent` | With `end: null`, extrapolate the previous joint segment for a terminal finger. Imported FBX bone tails may point across the anatomy and must not be used as finger tips. |
| `follows` | For a non-aligned bone: the aligned ancestor it moves with |
| `proposed_target` | A better target the rig offers that the fitter does not use yet (twist bones, fingers, the shield bone) |

The fit, per source mesh: every aligned bone's chain (head → `end` head) is rotated onto its target bone and scaled to
its length, clamped to `fit.scale_clamp`. Every vertex is moved by the weighted blend of its bones' transforms, and
its weights are folded into the target bones. A bone that is not aligned (twist, finger, socket, a part's own cloth or
hair bones) uses its nearest aligned ancestor (`fit.unmapped: nearest_mapped_ancestor`).

A bone may also carry `scale` and `offset`: use them where the two bodies share a joint but differ in size beyond it, such as
the head, the feet or the height of the chest. Measure both bodies; do not tune by eye. `tools/wardrobe/fitting.py` has an example.

To animate fingers, explicitly align each finger segment with its target and next source joint. Give terminal
segments `end: null, end_from_parent: true`. `proposed_target` remains informational; it never silently changes
existing bindings. Paired rigid pieces retain one anchor **per mesh**, both in the lab and Blender.

`dynamic_chains` lists cloth and hair bones that ship inside part files rather than the base skeleton (matched by name
prefix), with the socket they hang from and, where the rig has one, a better target such as the rig's cloak or skirt
chains. `attach_points` lists the pack's sockets and the layers they serve.

## Parts

One entry per part **type** (a helmet type, a left-hand type, and so on):

| Field | Meaning |
|---|---|
| `status` | `uo`: becomes an item on `uo_layer`. `merge`: folded into another part's item (lower arms into the Arms item). `extra`: no fitting layer; `candidate_slot` says what a new slot would be. `body`: part of the base body. `skip`: never used. |
| `uo_layer` | Layer id from the game's slots document, or `null` |
| `alternatives` | Other layers that fit some pieces of this type, chosen per asset |
| `pair` | The mirrored part. Left and right pieces become one item, because one UO layer is one item. |
| `studio_part` | Fit template in the studio (`helm`, `chest`, `arms`, `gloves`, `legs`, `boots`, `robe`, `cloak`, `skirt`, `weapon`, `shield`, `bow`, `quiver`) |
| `bind` | `canonical` (the UO model's own binder weights the item for its body part: cloak swing, robe and skirt leg push, smooth joints; use it unless there is a reason not to), `skinned` (keeps the pack's own bone weights) or `rigid` (moves with one bone; metal must not stretch) |
| `bind_part` | Which of the model binder's parts to use when it differs from `studio_part`, for example `robe` for a surcoat with `studio_part: chest`. Names are the `PARTS` and `RIGID` tables of `uo_bind_item.py`. |
| `space` | `source` (default: the pack's rest pose, moved onto the UO rig through the bone map) or `target` (the model was made directly on the UO rest pose: metres, Z up, facing -Y; no bone map is applied) |
| `place` | `canonical` puts a sword, shield or other held item into the hand with the model's own placement, so grip and angle match the original frames. The model stands upright with the grip down. |
| `offset` | Rest-pose offset in metres, applied before binding (for example helmet crown clearance) |
| `surface_clearance` | Optional rest-pose clearance in metres for close-fitting shells. Vertices within 5 cm of the body that penetrate its surface are projected outward before binding. Does not replace joint alignment or pose-time collision checks. |
| `conform` | Fits a garment that was made for another body: long faces are split, then the UO model's own fit script moves whole areas out of the skin for this kind of garment (`shirt`, `plate`, `robe`, `cloak`, ...). Folds keep their shape. Use it instead of `surface_clearance` for low-poly items. |
| `girth` | Target bone without `.L`/`.R` → how much wider the garment is made across that bone, for a source body that is thinner at the same joints. Length still comes from the bone map. |
| `outline` | Optional brightness of the 1-pixel edge, 0 to 1 (unset: matched to the client's items, about 0.38). Thin items such as blades are all edge and need about 0.85, or they turn black. |
| `rotate`, `scale` | Rest-pose rotation (degrees, XYZ about the item centre) and uniform scale |
| `depth_scale` | Front-to-back multiplier on Blender Y about the item centre, before rotation. Defaults to 1; changes depth without changing width or height. Saved slot values replace the mapping default; scoped corrections multiply it. |
| `hide_body` | `{enabled, outward, inward}`: CC4-style hiding of body faces under the part (metres along each face normal, rest pose), so the body cannot poke through or hold out holes in the sprite. `inward` is also how far the item may sit inside its own body region without being cut. Pinholes of up to 24 sprite pixels with visible cloth all round are closed; hands, head and neck always cut |
| `weighted_bones` | Bones the pack's parts of this type are weighted to (sampled) |

`uncovered_layers` lists the game's animated layers that the pack has no source for.

The facing-dependent draw order of the layers is game data, not pack data: `draw_order` in the game's
`equipment/layers.json` (`default`, plus `facings` for the ones that differ).

Tune `offset`, `rotate`, `scale`, `bind` and `hide_body` per slot in the [fit lab](../tools/fit-lab/README.md).

## Fit Lab catalog paths (`lab-items.json`)

`workspace/ultima-online/fit-lab/<pack>/lab-items.json` lists the lab's items. It has no JSON schema (it is a local,
ignored file written by the pack's own script), so this is its contract:

| Field | Meaning |
| --- | --- |
| `pack` | pack name |
| `root` | `repo` (relative to the repository, the cc0 starter) or `sidecar` (relative to `SPRITEMOTION_SIDECAR`, licensed packs) |
| `mapping` | the pack's mapping file, a forward-slash path relative to `root`, no `..` |
| `items[].files` | the item's source files, relative to `root` the same way |
| `items[].id/slot/part/family/palette` | as before |

Readers never join these by hand: `tools/fit-lab/labpaths.py` (`labpaths.load(path)`) returns the catalog with absolute
paths for the checkout that reads it, so a lab folder copied to another checkout or worktree builds with that
checkout's mapping. A catalog without `root` is the older form with absolute paths and still loads: when such a path is
outside this checkout and the same file exists under this repository or the sidecar, that file is used and one warning
is logged. A pack's own script writes the new form with `labpaths.relative(path, 'repo' | 'sidecar')`.

## Adding your own item

For a single new item no bone map is needed. Model it on the UO rest pose, export a self-contained GLB, then:

```
python tools/whole-outfit/run.py add     --pack DIR --id my-cap --slot Helm --file my-cap.glb
python tools/whole-outfit/run.py preview --catalog DIR --out preview.png --close head
python tools/whole-outfit/run.py build   --catalog DIR --work WORK --actions 0,4,9
python tools/whole-outfit/run.py export  --catalog DIR --work WORK --out OUT --name my-cap --action 0
```

`add` writes a valid mapping entry (`space: target`, `bind: canonical`) and the catalogue; adding the same id again
swaps the file and keeps a tuned fit. `preview` takes seconds, draws the item on the posed body and says when a model
is in centimetres, off the body or too dense. See [whole-outfit](../tools/whole-outfit/README.md).

## Adding a pack

1. Dump the pack's skeleton and the bones each part type is weighted to (a Blender script importing the base model and
   a few part files per type).
2. Write the mapping: align the main chains (pelvis, spine, neck, head, clavicles, arms, hands, legs, feet, toes),
   then let everything else follow. Map each part type to a layer, mark pairs, and choose rigid binding for hard pieces.
3. Validate it: `python -c "from spritemotion.schemas import validate, read_json; print(validate(read_json('<file>'), 'spritemotion.asset-pack', required=True))"`
   (an empty list means valid).
4. Build a preview job with `source_files`, `palette` (if the pack uses a palette texture) and `pack_mapping` in its
   settings, and review the fit on the contact sheet before running full builds.

### Independent left/right item offsets

The Fit tab provides Left/Right X, Y and Z offsets for an individual item, useful for paired gloves and boots.
These add to the shared fit in Blender XYZ metres before animation. Left/right refer to the character,
not the screen; mirrored UO directions mirror the fitted result. Target-rig bone weights select each side,
including meshes containing both limbs. Neutral bones are unchanged. Each side can be reset separately;
autosave, backups and undo/redo include these offsets. Existing saves default to zero.
The adjustment document stores these as `items.<id>.sides.left` and `.right` three-number vectors.
