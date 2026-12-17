"""Test that replace_in_place correctly removes _fixed duplicates from registry."""
import tempfile
from pathlib import Path
import numpy as np
import pytest

try:
    import trimesh
except Exception:
    trimesh = None

try:
    import pyg4ometry
except Exception:
    pyg4ometry = None

# Load the cad_g4_conv module
import importlib.util
spec = importlib.util.spec_from_file_location("cad_g4_conv_mod", str(Path(__file__).resolve().parents[1] / "cad_g4_conv.py"))
cad_mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cad_mod)


@pytest.mark.skipif(trimesh is None or pyg4ometry is None, reason="trimesh or pyg4ometry not installed")
def test_no_fixed_duplicates_in_registry(tmp_path):
    """Test that with replace_in_place=True, no _fixed duplicates exist in the registry."""
    
    # Create a broken cube
    cube = trimesh.creation.box(extents=(10, 10, 10))
    faces = cube.faces.copy()
    cube.faces = faces[:-1]  # Make it non-watertight
    
    # Save to STL
    stl_file = tmp_path / "broken.stl"
    cube.export(str(stl_file))
    
    # Convert to GDML - automatic check and repair will run
    out_gdml = tmp_path / "test.gdml"
    reg = cad_mod.convert_single_stl_to_gdml(stl_file, out_gdml, center_origin=True)
    
    # After automatic repair with replace_in_place=True, _fixed solids should NOT exist
    # (they are cleaned up and replaced with the original name)
    fixed_count = sum(1 for name in reg.solidDict.keys() if name.endswith('_fixed'))
    double_fixed_count = sum(1 for name in reg.solidDict.keys() if name.endswith('_fixed_fixed'))

    # With replace_in_place=True, no _fixed solids should exist
    assert fixed_count == 0, f"Expected 0 _fixed solids with replace_in_place=True, got {fixed_count}"
    # Should NOT have any double-fixed solids
    assert double_fixed_count == 0, f"Should not have _fixed_fixed solids, got {double_fixed_count}"


@pytest.mark.parametrize("center", [False, True])
@pytest.mark.parametrize("workflow", ["single", "step"])
def test_stl_world_contains_offset_mesh(tmp_path, monkeypatch, center, workflow):
    cube = trimesh.creation.box(extents=(10, 20, 30))
    cube.apply_translation((100, 30, -15))
    stl = tmp_path / "cube.stl"
    cube.export(str(stl))
    output = tmp_path / "cube.gdml"

    if workflow == "single":
        cad_mod.convert_single_stl_to_gdml(stl, output, center_origin=center)
    else:
        monkeypatch.setattr(cad_mod, "_print_step_tree", lambda path: None)
        monkeypatch.setattr(cad_mod, "_extract_step_placements", lambda path: {
            "cube": {"rot": [0, 0, 0], "tra": [0, 0, 0]}
        })
        cad_mod.convert_stl_to_gdml(tmp_path, tmp_path / "unused.step", output, center_origin=center)

    world = pyg4ometry.gdml.Reader(str(output)).getRegistry().getWorldVolume()
    bounds = np.asarray(world.extent(includeBoundingSolid=True))
    geometry = np.asarray(world.extent(includeBoundingSolid=False))
    assert np.all(bounds[0] < geometry[0])
    assert np.all(bounds[1] > geometry[1])
    expected_size = [12, 24, 36] if center else [212, 84, 66]
    assert bounds[1] - bounds[0] == pytest.approx(expected_size)
