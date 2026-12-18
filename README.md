# SpriteMotion

[![CI](https://github.com/DatMoshu/SpriteMotion/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/DatMoshu/SpriteMotion/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

<!-- hero-gif -->
![A CC0 starter outfit on Levy's UO_Model3D body, rendered by SpriteMotion: the walk in the five stored directions](https://raw.githubusercontent.com/wiki/DatMoshu/SpriteMotion/images/outfit-walk-5dir.gif)

**Author new equipment for Ultima Online's classic 2D characters: fit a 3D item on the animated UO body,
render it in Blender, and get client-ready frames for every action and facing.**

SpriteMotion is a local, MIT-licensed toolkit. It runs on your machine. Your models, game data and generated
content never leave it.

> **Status: development preview (0.2.0, unreleased).** The authoring path works end to end. Coverage of every
> action, facing and slot, and in-game validation, are still in progress. See the [roadmap](ROADMAP.md).

## How it works

```
 3D item / template / asset-pack part
        │
        ▼
 Content Studio ──► Fit Lab ──► Blender build ──► review sheets, .vd, client import package
 (import, build)   (place, tune,   (35 actions ×
                    hide body)      5 stored directions)
```

1. **Bring an item.** Import a GLB, FBX, STL or `.blend` file, pick a bundled CC0 starter, or configure a procedural
   template in **Content Studio**.
2. **Fit it.** In **Fit Lab**, place it on the animated body through the UO camera. Tune offset, rotation, scale and
   binding per slot, and hide body faces under clothing so nothing pokes through.
3. **Build it.** Blender binds the item to the canonical 54-bone rig and renders transparent frames on a
   256 × 256 canvas. It writes a UOFiddler `.vd` file, review atlases and an import package.
4. **Stage it.** Client staging writes patched *copies* of the client files plus a cosmetic ModernUO/ServUO item
   class. Your client installation is never modified.

The body is **UO_Model3D v13 by Levy**: a rigged 3D rebuild of UO body 0x190, with 54 bones and the 35 original
actions. It is vendored in [`third_party/UO_Model3D_v13`](third_party/UO_Model3D_v13/NOTICE.md) with the
author's permission.

## Components

| Component | Purpose | Docs |
|---|---|---|
| Content Studio | Import or configure an item, build previews or full builds, review all 8 facings, download outputs | [tools/uo-content](tools/uo-content/README.md) |
| Fit Lab | Live 3D fitting per slot, scoped corrections, body hiding, Blender render pane, undo/history/autosave | [tools/fit-lab](tools/fit-lab/README.md) |
| Blender build pipeline | Bind, render, validate and package; selective rebuild of changed blocks only | [tools/uo-content](tools/uo-content/README.md#outputs-and-importing) |
| Whole-outfit render | Build every piece of an outfit and composite it in client layer order | [tools/whole-outfit](tools/whole-outfit/README.md) |
| Client staging | Patched client-file copies, inventory art, tiledata and server item class | [tools/uo-content](tools/uo-content/README.md#outputs-and-importing) |
| Transfer export | Hand a finished job to another tool (for example, GUO's importer) | [docs/transfer-artifact.md](docs/transfer-artifact.md) |
| Sprite Pose Editor | The earlier reconstruction workflow: annotate sprites and fit a rig to them | [tools/sprite-pose-editor](tools/sprite-pose-editor/README.md) |

## Quick start

**Requirements:** Python 3.10+, Blender 4.2+ (set `SPRITEMOTION_BLENDER` if it is not found automatically) and
Git LFS. Client staging and original-sprite reference views also need your own, legally obtained UO client
(`SPRITEMOTION_UO_SOURCE`). Godot is only needed for the Sprite Pose Editor.

```powershell
git clone https://github.com/DatMoshu/SpriteMotion.git
cd SpriteMotion
git lfs install; git lfs pull                                              # example GLBs and the body scene
python tools/worktree-venv/run.py                                          # creates this checkout's environment
python tools/uo-content/pipeline.py setup --source third_party/UO_Model3D_v13   # installs the body backend
launchers\editor\workbench.bat cc0-starter                                 # Content Studio + Fit Lab
```

Content Studio opens at <http://127.0.0.1:8772> and Fit Lab at <http://127.0.0.1:8774>. On Linux and macOS, use
the `.sh` twin of each launcher, for example `sh launchers/editor/workbench.sh cc0-starter`.

Next steps: the [Installation](https://github.com/DatMoshu/SpriteMotion/wiki/Installation) page covers every
setting, and the [Workbench quick tour](https://github.com/DatMoshu/SpriteMotion/wiki/Quick-Tour-Workbench) walks
through a first build.

## Documentation

| Topic | Where |
|---|---|
| Installation, quick tour, task guides, gallery, FAQ | [Wiki](https://github.com/DatMoshu/SpriteMotion/wiki) |
| Fit a slot, render end to end, masking, export to GUO | [docs/guides](docs/guides) |
| Data contracts (JSON schemas, file formats) | [docs/data_formats.md](docs/data_formats.md), [common/schemas](common/schemas) |
| Shared Python package (`spritemotion`) | [docs/core-package.md](docs/core-package.md) |
| Body occlusion and masking rules | [docs/body-occlusion.md](docs/body-occlusion.md) |
| Using a third-party asset pack | [docs/asset-packs.md](docs/asset-packs.md) |
| Where generated files are stored | [docs/local-storage.md](docs/local-storage.md) |
| Every launcher | [launchers/README.md](launchers/README.md) |

## Repository layout

```
common/            shared Python package, imported as `spritemotion` (schemas, fit rules, storage, transfer)
games/<game>/      game adapter: extraction, profiles, annotations, equipment slots, outfit lab
tools/<job>/       one folder per job, each with its own entry point (run.py, studio.py, ...)
launchers/         .bat/.sh launchers grouped by job: editor/, pipeline/, dev/
examples/          procedural sample character and the audited CC0 starter equipment (Git LFS)
third_party/       UO_Model3D v13 (Levy), vendored with permission
docs/              reference documentation and task guides
tests/             unit and integration tests
```

Generated files (builds, renders, environments) live outside the checkout, under `SPRITEMOTION_WORK_ROOT`.
See [docs/local-storage.md](docs/local-storage.md).

## What is and is not in this repository

**Included:** source code, web tools, schemas, the UO game adapter, annotations, the vendored UO_Model3D body
(with original-client data stripped), a procedural sample character, and
[CC0 starter equipment](examples/cc0-starter/README.md) covering all 25 UO layer routes. Licenses and provenance
hashes are included.

**Not included, and never accepted in a pull request:** UO client files, extracted sprites or renders of game art,
commercial asset packs or their mappings, and generated game content. Licensed packs belong in a private local
sidecar (`SPRITEMOTION_SIDECAR`). `tests/integration/test_repository.py` enforces these rules.

## Development

```powershell
launchers\dev\worktree-venv.bat     # once per checkout
launchers\dev\all-gates.bat         # pytest, outfit-lab unittest, agent-instruction check
```

CI runs the source checks and the package build. It cannot certify Blender rendering or in-game behaviour, so a
pull request that changes fitting or rendering must include render evidence. Read [CONTRIBUTING.md](CONTRIBUTING.md)
before opening one. `main` is protected and requires the `guard` and `build` checks plus code-owner review.

## Contributing

The open problem is parity: every item looking right in every action, facing and client. The [roadmap](ROADMAP.md)
lists the acceptance gates and where help is wanted. Ask questions in
[Discussions](https://github.com/DatMoshu/SpriteMotion/discussions). Report a pose that does not match original
equipment with the **Parity gap** issue template. See also [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) and
[SECURITY.md](SECURITY.md).

## Credits and license

- Code, schemas, documentation and annotations: **MIT**, see [LICENSE](LICENSE).
- UO_Model3D v13 and the contributed `.vd`/gump tools: **Levy**, included with permission. See
  [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
- CC0 starter equipment: [Quaternius](https://quaternius.com/) and [Kenney](https://kenney.nl/), plus original
  CC0 accessories.

Ultima Online is a trademark of its owner. SpriteMotion is not affiliated with or endorsed by it.
