# Whole-outfit render

Add an item, see it on the posed body in seconds, build it as sprites, and stack a whole outfit the way the client draws
it. Faults that only show when pieces meet (a hair piece that renders empty, a cloak drawn on the wrong side) are
visible in one sheet. Launcher: `launchers/dev/whole-outfit.bat` / `.sh`.

```
python tools/whole-outfit/run.py add       --pack DIR --id cap --slot Helm --file cap.glb [--held weapon1h]
python tools/whole-outfit/run.py preview   --catalog CATALOG --out sheet.png [--close head] [--poses rest,0:3,9:3] ITEM_ID...
python tools/whole-outfit/run.py build     --catalog CATALOG --work DIR [--adjustments lab-adjustments.json] [--actions 0,4,9 | full] [--parallel 4] ITEM_ID...
python tools/whole-outfit/run.py composite --catalog CATALOG --work DIR --out DIR [--items a,b] [--direction 2] [--story ID]
python tools/whole-outfit/run.py export    --catalog CATALOG --work DIR --out DIR --name walk-outfit --action 0 [--items a,b] [--scale 4]
```

`CATALOG` is a Fit Lab `lab-items.json`, a pack folder that holds one, or `cc0-starter` for the bundled pack.

| Command | What it does |
| --- | --- |
| `add` | Registers a model made on the UO rest pose (metres, Z up, facing -Y) as an item of your own pack: writes `DIR/outfit-mapping.json` and `DIR/lab-items.json`. The same id again swaps the file and keeps the tuned fit. `--held` is for weapons and shields, modelled upright with the grip down. |
| `preview` | Draws the items on the posed body with real depth and texture, and warns about wrong units, a position off the body, or too many vertices. Settle fits here; it does not build sprites. |
| `build` | One job per item, recorded in `DIR/jobs.json`. Items whose mesh, fit and renderer are unchanged are skipped, so the same command resumes an interrupted batch. `--parallel N` runs N at once, each with its own content store under `DIR/content`, at idle priority and with about a quarter of the CPU threads in total (`SPRITEMOTION_RENDER_THREADS` sets the threads per job). |
| `composite` | One contact sheet per action (5 directions x frames), an all-actions overview, walk and spell GIFs and a per-slot table (`validated`, clipped, empty, edge-touching and speck counts). Names follow `spritemotion_<story>_<subject>_<kind>_<YYYYMMDD-HHMM>.<ext>`. A frame that touches the canvas edge is left out and counted. |
| `export` | One action for review or a page: native 256 x 256 frames in client colours (`frames/`), a contact sheet, a GIF and a lossless APNG, plus `export.json` with the checks. Enlargement repeats whole pixels; nothing is smoothed. |

How the picture matches the client:

- **Draw order** depends on the facing (`draw_order` in `games/ultima-online/equipment/layers.json`): the cloak is drawn
  first only facing south-east, and over the body from the other sides.
- **Timing** is 80 ms per frame, the client's character delay. One-shot actions hold their last frame.
- **Colour** is 5 bits per channel with on/off transparency. A GIF uses one palette for all its frames, so colours do not
  flicker; the APNG and the frames are exact.
- **Body**: the vendored body is grey, as in the client files, and is tinted with `--skin '#RRGGBB'` (or `none`). It is
  rendered once per model into `SPRITEMOTION_WORK_ROOT/body-frames` and shared with the item review page.

`build` needs the canonical model installed in this checkout (`tools/uo-content/pipeline.py setup`) and Blender
(`SPRITEMOTION_BLENDER`).

`DIR` and `--out` must be outside the checkout (the tool refuses paths inside it); use a folder under
`SPRITEMOTION_WORK_ROOT`. Output from a licensed or game-derived pack stays private. The CC0 starter on the vendored
body is redistributable; the [wiki gallery](https://github.com/DatMoshu/SpriteMotion/wiki/Gallery) shows it.
