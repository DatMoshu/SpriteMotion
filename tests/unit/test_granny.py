"""The Granny 1 reader, on synthetic files."""
import importlib.util
from pathlib import Path

import numpy as np
import pytest
from spritemotion import granny

_spec = importlib.util.spec_from_file_location('grn_writer', Path(__file__).parents[1]/'fixtures/grn_writer.py')
grn = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(grn)
BONES = [('Bip01', -1, (0, 0, 1)), ('Bip01 Spine', 0, (0, 0, .25)), ('Bip01 Head', 1, (0, .5, .25))]
TRIANGLES = [(((0, 0, 1), (1, 0, 1), (0, 1, 1)), 1), (((0, 0, 2), (1, 0, 2), (0, 1, 2)), 2)]


def test_reads_names_rest_pose_mesh_weights_and_texture(tmp_path):
    model = granny.read(grn.write(tmp_path/'a.grn', BONES, TRIANGLES, 'C:\\art\\UT128_cloak.tga'))
    assert [(b.name, b.parent) for b in model.bones] == [('Bip01', -1), ('Bip01 Spine', 0), ('Bip01 Head', 1)]
    np.testing.assert_allclose(model.bones[2].world[:3, 3], (0, .5, 1.5))
    mesh, = model.meshes
    assert mesh.points.shape == (6, 3) and mesh.faces.tolist() == [[0, 1, 2], [3, 4, 5]] and mesh.face_texcoords.tolist() == [[0, 1, 2], [3, 4, 5]]
    assert mesh.bones.tolist() == [1, 1, 1, 2, 2, 2] and mesh.weights.sum() == 6 and model.texture == 'UT128_cloak' and not model.warnings


def test_reads_a_motion_and_samples_between_keys(tmp_path):
    model = granny.read(grn.write(tmp_path/'walk.grn', BONES, tracks=[(1, (0., 1.), ((0, 0, 0), (2, 0, 0)))]))
    assert model.tracks[0].bone == 'Bip01 Spine' and model.duration == 1
    position, rotation = granny.sample(model.tracks[0], .25)
    np.testing.assert_allclose(position, (.5, 0, 0)); np.testing.assert_allclose(rotation, (0, 0, 0, 1))


@pytest.mark.parametrize('damage', [lambda b: b[:40], lambda b: b'\0'*len(b), lambda b: b[:len(b)-150]])
def test_a_damaged_file_is_reported_not_guessed(tmp_path, damage):
    path = grn.write(tmp_path/'bad.grn', BONES, TRIANGLES); path.write_bytes(damage(path.read_bytes()))
    try: model = granny.read(path)
    except granny.GrannyError as error: assert str(error)
    else: assert model.warnings or not model.meshes


def test_a_skeleton_that_loops_is_refused():
    with pytest.raises(granny.GrannyError): granny.world_matrices([1, 0], [np.eye(4)]*2)
