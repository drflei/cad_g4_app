"""Round-trip tests for STEP assembly conversion."""
import importlib.util
import math
from pathlib import Path

import numpy as np
import pyg4ometry
import pytest


spec = importlib.util.spec_from_file_location(
    "cad_g4_conv_mod", Path(__file__).resolve().parents[1] / "cad_g4_conv.py"
)
cad = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cad)


def _write_step(path, assembly=True, multiple=False):
    oce = pyg4ometry.pyoce
    app = oce.XCAFApp.XCAFApp_Application.GetApplication()
    doc = app.NewDocument(oce.TCollection.TCollection_ExtendedString("MDTV-CAF"))
    tool = oce.XCAFDoc.XCAFDoc_DocumentTool.ShapeTool(doc.Main())
    part = tool.AddShape(oce.BRepPrimAPI.BRepPrimAPI_MakeBox(10., 20., 30.).Shape(), False, True)
    if assembly:
        module = tool.NewShape()
        tool.AddComponent(module, part, oce.TopLoc.TopLoc_Location())
        root = tool.NewShape()
        tool.AddComponent(root, module, oce.TopLoc.TopLoc_Location())
        transform = oce.gp.gp_Trsf()
        transform.SetRotation(
            oce.gp.gp_Ax1(oce.gp.gp_Pnt(0., 0., 0.), oce.gp.gp_Dir(0., 0., 1.)),
            math.pi / 2,
        )
        transform.SetTranslationPart(oce.gp.gp_Vec(70., 0., 0.))
        tool.AddComponent(root, module, oce.TopLoc.TopLoc_Location(transform))
        tool.UpdateAssemblies()
    if multiple:
        tool.AddShape(oce.BRepPrimAPI.BRepPrimAPI_MakeBox(2., 3., 4.).Shape(), False, True)
    writer = oce.STEPCAFControl.STEPCAFControl_Writer()
    writer.Transfer(doc)
    writer.WriteFile(str(path))


@pytest.mark.parametrize("center", [False, True])
def test_nested_repeated_assembly_round_trip(tmp_path, center):
    step = tmp_path / "assembly.step"
    output = tmp_path / "assembly.gdml"
    _write_step(step)
    reg = cad.convert_step_to_gdml(step, output, center_origin=center)
    loaded = pyg4ometry.gdml.Reader(str(output)).getRegistry()
    for registry in (reg, loaded):
        world = registry.getWorldVolume()
        assert len(world.daughterVolumes) == 1
        root_placement = world.daughterVolumes[0]
        assert root_placement.position.eval() == pytest.approx([-35, -10, -15] if center else [0, 0, 0])
        root = root_placement.logicalVolume
        assert root.type == "assembly"
        assert len(root.daughterVolumes) == 2
        assert sorted(pv.position.eval()[0] for pv in root.daughterVolumes) == pytest.approx([0, 70])
        assert root.daughterVolumes[0].logicalVolume is root.daughterVolumes[1].logicalVolume
        module = root.daughterVolumes[0].logicalVolume
        assert module.type == "assembly"
        assert len(module.daughterVolumes) == 1
        assert module.daughterVolumes[0].logicalVolume.material.name == "G4_Al"
        extent = world.extent(includeBoundingSolid=False)
        assert np.asarray(extent) == pytest.approx(
            np.asarray([[-35, -10, -15], [35, 10, 15]] if center else [[0, 0, 0], [70, 20, 30]])
        )
        world_bounds = np.asarray(world.extent(includeBoundingSolid=True))
        assert np.all(world_bounds[0] < np.asarray(extent)[0])
        assert np.all(world_bounds[1] > np.asarray(extent)[1])


def test_single_part_and_multiple_roots(tmp_path):
    step = tmp_path / "parts.step"
    output = tmp_path / "parts.gdml"
    _write_step(step, assembly=False, multiple=True)
    reg = cad.convert_step_to_gdml(step, output)
    assert len(reg.getWorldVolume().daughterVolumes) == 2
    loaded = pyg4ometry.gdml.Reader(str(output)).getRegistry()
    assert len(loaded.getWorldVolume().daughterVolumes) == 2


def test_hierarchy_conversion_does_not_silently_flatten(tmp_path, monkeypatch):
    step = tmp_path / "assembly.step"
    output = tmp_path / "assembly.gdml"
    _write_step(step)

    def fail(*args, **kwargs):
        raise ValueError("invalid component")

    monkeypatch.setattr(cad, "_build_hierarchy_manually", fail)
    with pytest.raises(ValueError, match="invalid component"):
        cad.convert_step_to_gdml(step, output)
    assert not output.exists()


def test_flat_mode_remains_explicit(tmp_path):
    step = tmp_path / "assembly.step"
    output = tmp_path / "flat.gdml"
    _write_step(step)
    reg = cad.convert_step_to_gdml(step, output, use_hierarchy=False)
    world = reg.getWorldVolume()
    assert len(world.daughterVolumes) == 1
    assert world.daughterVolumes[0].logicalVolume.solid.type == "TessellatedSolid"
    assert not world.daughterVolumes[0].logicalVolume.daughterVolumes
