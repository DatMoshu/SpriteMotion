"""The bare body as sprite frames, rendered once per model and shared by reviews and outfit previews.

The public UO_Model3D carries no original client frames, so an item review would show clothes floating in the air. These
frames come from the model itself and are kept under SPRITEMOTION_WORK_ROOT/body-frames, keyed by model and renderer.
"""
import hashlib
import os
from pathlib import Path
import shutil
import time
import uuid

SKIN = '#d9a27a'
HERE = Path(__file__).resolve().parent


def cache_folder():
    import pipeline
    key = ''.join(pipeline.sha(pipeline.BACKEND/name) for name in ('model/UO_Body_0x190.blend', 'pipeline/render_uo_layer.py'))
    return pipeline._paths.work_root()/'body-frames'/hashlib.sha256(key.encode()).hexdigest()[:12]


def folders(root):
    """{action id: folder} from the names the renderer writes (NN_action_name)."""
    return {int(p.name.split('_')[0]): p for p in Path(root).iterdir() if p.is_dir()} if Path(root).is_dir() else {}


def ensure(actions, wait=900):
    """{action: folder with dir0..dir4/NN.png}; renders the missing actions with Blender first (a few seconds each)."""
    import pipeline
    cache = cache_folder(); frames = cache/'frames'; actions = set(actions)
    if actions <= set(folders(frames)): return folders(frames)
    store, deadline = pipeline.storage.Store(cache), time.time()+wait
    while True:
        try:
            with store.lock():
                missing = sorted(actions-set(folders(frames)))
                if missing: _render(pipeline, store, cache, frames, missing)
                return folders(frames)
        except ValueError as error:                      # another build is rendering the same body: wait for it
            if '.storage.lock' not in str(error) or time.time() > deadline: raise
            time.sleep(1)


def _render(pipeline, store, cache, frames, actions):
    stage = cache/('stage-'+uuid.uuid4().hex[:8]); stage.mkdir(parents=True); frames.mkdir(exist_ok=True)
    try:
        with (cache/'render.log').open('w', encoding='utf-8') as log:
            result = store.process([pipeline.blender_path(), '--background', '--factory-startup', '--python-exit-code', '1',
                                    str(pipeline.BACKEND/'model/UO_Body_0x190.blend'), '--python', str(HERE/'body_render.py'), '--',
                                    str(pipeline.BACKEND), str(stage)+'/', ','.join(map(str, actions))], stage, stdout=log, stderr=log)
        if result: raise RuntimeError(f'The body render failed; see {cache/"render.log"}.')
        for folder in (stage/'body/frames').iterdir(): os.replace(folder, frames/folder.name)
    finally:
        shutil.rmtree(stage, ignore_errors=True)


def skin_tone(image, colour=SKIN):
    """Hue the grey body the way the client does: brightness picks a step on a ramp of one colour. The ramp is our own
    (dark warm shadow, the colour, a pale highlight), not a hue from the game files."""
    import numpy as np
    from PIL import Image
    if not colour or colour == 'none': return image
    if len(colour) != 7 or colour[0] != '#': raise ValueError('--skin must be #RRGGBB or none.')
    mid = np.array([int(colour[i:i+2], 16) for i in (1, 3, 5)], float)
    px = np.array(image.convert('RGBA')); level = px[..., :3].max(-1)/255.
    stops = np.stack([[0, 0, 0], mid*[.42, .3, .3], mid, 255-(255-mid)*.55])
    ramp = np.stack([np.interp(level, [0, .3, .72, 1], stops[:, c]) for c in range(3)], -1)
    px[..., :3] = np.clip(ramp+.5, 0, 255).astype(np.uint8)
    return Image.fromarray(px)
