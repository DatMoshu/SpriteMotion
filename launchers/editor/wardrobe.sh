#!/usr/bin/env bash
# Open the Wardrobe (browse local 3D client models, dress the animated character, save outfits, export sprites) on http://127.0.0.1:8776 and keep it running here until Ctrl+C.
# args: [--folder <Models folder>] [--port <port>] [--no-browser]
set -euo pipefail
. "$(dirname "${BASH_SOURCE[0]}")/../_shared/common.sh"
sm_need_python
exec "$SPRITEMOTION_PYTHON" tools/wardrobe/run.py "$@"
