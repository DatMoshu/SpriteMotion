"""The shared body render: made once per model, only for missing actions, and never fatal for a finished item build."""
import sys
from pathlib import Path

import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'tools/uo-content'))
import body_frames
import pipeline


@pytest.fixture
def cache(tmp_path, monkeypatch):
    calls = []

    class Fake(pipeline.storage.Store):
        def process(self, command, *args, **kwargs):
            stage, actions = Path(command[-2]), command[-1]; calls.append(actions)
            for action in actions.split(','):
                folder = stage/f'body/frames/{int(action):02d}_thing/dir0'; folder.mkdir(parents=True)
                Image.new('RGBA', (256, 256)).save(folder/'00.png')
            return 0
    monkeypatch.setattr(body_frames, 'cache_folder', lambda: tmp_path/'cache')
    monkeypatch.setattr(pipeline.storage, 'Store', Fake)
    monkeypatch.setattr(pipeline, 'blender_path', lambda: 'blender')
    return calls


def test_only_missing_actions_are_rendered(cache, tmp_path):
    assert set(body_frames.ensure([0, 4])) == {0, 4}
    assert set(body_frames.ensure([4])) == {0, 4}
    assert set(body_frames.ensure([4, 9])) == {0, 4, 9}
    assert cache == ['0,4', '9']
    assert not list((tmp_path/'cache').glob('stage-*'))


def test_a_failed_render_leaves_no_partial_actions(cache, tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline.storage.Store, 'process', lambda self, *a, **k: 1)
    with pytest.raises(RuntimeError, match='render.log'): body_frames.ensure([0])
    assert body_frames.folders(tmp_path/'cache/frames') == {}
    assert not list((tmp_path/'cache').glob('stage-*'))


def test_the_cache_key_follows_the_model_and_the_renderer(monkeypatch):
    first = body_frames.cache_folder()
    real = pipeline.sha
    monkeypatch.setattr(pipeline, 'sha', lambda p: 'changed' if str(p).endswith('render_uo_layer.py') else real(p))
    assert body_frames.cache_folder() != first


def test_skin_colour_is_checked():
    image = Image.new('RGBA', (1, 1), (128, 128, 128, 255))
    assert body_frames.skin_tone(image, 'none') is image
    with pytest.raises(ValueError, match='RRGGBB'): body_frames.skin_tone(image, 'brown')
