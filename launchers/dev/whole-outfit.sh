#!/usr/bin/env bash
# Add your own item to a pack, preview its fit on the character, build outfits and export wiki or client media (local output, prints a per-slot table).
# args: add|preview|build|body|composite|export ... (see tools/whole-outfit/run.py --help)
set -euo pipefail
. "$(dirname "${BASH_SOURCE[0]}")/../_shared/common.sh"
sm_need_python
"$SPRITEMOTION_PYTHON" tools/whole-outfit/run.py "$@"
