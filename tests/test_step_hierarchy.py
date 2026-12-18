"""Round-trip tests for STEP assembly conversion."""
import importlib.util
import itertools
import math
from pathlib import Path

import numpy as np
import pyg4ometry
import pytest
import trimesh


spec = importlib.util.spec_from_file_location(
    "cad_g4_conv_mod", Path(__file__).resolve().parents[1] / "cad_g4_conv.py"
)
cad = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cad)


def _write_step(path, assembly=True, multiple=False, nested_rotation=False):
    oce = pyg4ometry.pyoce
    app = oce.XCAFApp.XCAFApp_Application.GetApplication()
    doc = app.NewDocument(oce.TCollection.TCollection_ExtendedString("MDTV-CAF"))
    tool = oce.XCAFDoc.XCAFDoc_DocumentTool.ShapeTool(doc.Main())
    part = tool.AddShape(oce.BRepPrimAPI.BRepPrimAPI_MakeBox(10., 20., 30.).Shape(), False, True)
    if assembly:
        module = tool.NewShape()
        inner = oce.gp.gp_Trsf()
        if nested_rotation:
            inner.SetRotation(
                oce.gp.gp_Ax1(oce.gp.gp_Pnt(0., 0., 0.), oce.gp.gp_Dir(0., 1., 0.)),
                math.pi / 2,
            )
            inner.SetTranslationPart(oce.gp.gp_Vec(4., 3., 2.))
        tool.AddComponent(module, part, oce.TopLoc.TopLoc_Location(inner))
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


def _write_step_with_open_component(path, include_solid=True):
    oce = pyg4ometry.pyoce
    app = oce.XCAFApp.XCAFApp_Application.GetApplication()
    doc = app.NewDocument(oce.TCollection.TCollection_ExtendedString("MDTV-CAF"))
    tool = oce.XCAFDoc.XCAFDoc_DocumentTool.ShapeTool(doc.Main())
    far_box = oce.BRepPrimAPI.BRepPrimAPI_MakeBox(oce.gp.gp_Pnt(1000., 0., 0.), 10., 20., 30.).Shape()
    faces = oce.TopExp.TopExp_Explorer(far_box, oce.TopAbs.TopAbs_FACE, oce.TopAbs.TopAbs_SHAPE)
    surface = tool.AddShape(faces.Current(), False, True)
    open_module = tool.NewShape()
    tool.AddComponent(open_module, surface, oce.TopLoc.TopLoc_Location())
    root = tool.NewShape()
    tool.AddComponent(root, open_module, oce.TopLoc.TopLoc_Location())
    if include_solid:
        solid = tool.AddShape(oce.BRepPrimAPI.BRepPrimAPI_MakeBox(10., 20., 30.).Shape(), False, True)
        tool.AddComponent(root, solid, oce.TopLoc.TopLoc_Location())
    tool.UpdateAssemblies()
    writer = oce.STEPCAFControl.STEPCAFControl_Writer()
    writer.Transfer(doc)
    writer.WriteFile(str(path))


def test_solid_extraction_omits_faces_outside_solids():
    oce = pyg4ometry.pyoce
    builder = oce.BRep.BRep_Builder()
    compound = oce.TopoDS.TopoDS_Compound()
    builder.MakeCompound(compound)
    builder.Add(compound, oce.BRepPrimAPI.BRepPrimAPI_MakeBox(10., 20., 30.).Shape())
    far_box = oce.BRepPrimAPI.BRepPrimAPI_MakeBox(oce.gp.gp_Pnt(1000., 0., 0.), 10., 20., 30.).Shape()
    faces = oce.TopExp.TopExp_Explorer(far_box, oce.TopAbs.TopAbs_FACE, oce.TopAbs.TopAbs_SHAPE)
    builder.Add(compound, faces.Current())

    solids, count = cad._oce_closed_solids(compound)
    assert count == 1
    assert oce.pythonHelpers.shapeTopology(solids)["nFace"] == 6
    assert np.asarray(cad._oce_shape_bbox(solids)) == pytest.approx(
        np.array([[0., 0., 0.], [10., 20., 30.]])
    )


def test_shell_approximation_preserves_solids_and_reports_standalone_faces():
    oce = pyg4ometry.pyoce
    builder = oce.BRep.BRep_Builder()
    compound = oce.TopoDS.TopoDS_Compound()
    builder.MakeCompound(compound)
    builder.Add(compound, oce.BRepPrimAPI.BRepPrimAPI_MakeBox(10., 20., 30.).Shape())
    far_box = oce.BRepPrimAPI.BRepPrimAPI_MakeBox(oce.gp.gp_Pnt(1000., 0., 0.), 10., 20., 30.).Shape()
    faces = oce.TopExp.TopExp_Explorer(far_box, oce.TopAbs.TopAbs_FACE, oce.TopAbs.TopAbs_SHAPE)
    builder.Add(compound, faces.Current())

    _, count, bounds, meshes, report = cad._oce_approximate_open_shells(compound)
    assert count == 1
    assert not meshes
    assert report["standalone_faces"] == 1
    assert np.asarray(cad._oce_shape_bbox(bounds)) == pytest.approx(
        np.array([[0., 0., 0.], [10., 20., 30.]])
    )


def _write_step_with_shells(path):
    oce = pyg4ometry.pyoce
    app = oce.XCAFApp.XCAFApp_Application.GetApplication()
    doc = app.NewDocument(oce.TCollection.TCollection_ExtendedString("MDTV-CAF"))
    tool = oce.XCAFDoc.XCAFDoc_DocumentTool.ShapeTool(doc.Main())
    builder = oce.BRep.BRep_Builder()
    compound = oce.TopoDS.TopoDS_Compound()
    builder.MakeCompound(compound)
    closed_box = oce.BRepPrimAPI.BRepPrimAPI_MakeBox(10., 20., 30.).Shape()
    shells = oce.TopExp.TopExp_Explorer(closed_box, oce.TopAbs.TopAbs_SHELL, oce.TopAbs.TopAbs_SHAPE)
    builder.Add(compound, shells.Current())
    open_box = oce.BRepPrimAPI.BRepPrimAPI_MakeBox(
        oce.gp.gp_Pnt(30., 0., 0.), 10., 20., 30.
    ).Shape()
    faces = oce.TopExp.TopExp_Explorer(open_box, oce.TopAbs.TopAbs_FACE, oce.TopAbs.TopAbs_SHAPE)
    sewing = oce.BRepBuilder.BRepBuilderAPI_Sewing(1e-6, True, True, True, False)
    for _ in range(3):
        sewing.Add(faces.Current())
        faces.Next()
    sewing.Perform(oce.Message.Message_ProgressRange())
    builder.Add(compound, sewing.SewedShape())
    tool.AddShape(compound, False, True)
    writer = oce.STEPCAFControl.STEPCAFControl_Writer()
    writer.Transfer(doc)
    writer.WriteFile(str(path))


@pytest.mark.parametrize("hierarchy", [True, False])
def test_step_shell_approximations_are_opt_in_and_round_trip(tmp_path, caplog, monkeypatch, hierarchy):
    step = tmp_path / "shells.step"
    output = tmp_path / "shells.gdml"
    _write_step_with_shells(step)
    with pytest.raises(ValueError, match="no closed solids"):
        cad.convert_step_to_gdml(step, output, use_hierarchy=hierarchy)
    assert not output.exists()

    checked = []
    monkeypatch.setattr(cad, "_check_repaired_geometry_overlaps",
                        lambda path: checked.append((path, path.exists())))
    registry = cad.convert_step_to_gdml(
        step, output, use_hierarchy=hierarchy, approximate_open_shells=True, center_origin=True
    )
    assert checked == [(output, True)]
    assert "1 convex hull approximations" in caplog.text
    for reg in (registry, pyg4ometry.gdml.Reader(str(output)).getRegistry()):
        world = reg.getWorldVolume()
        assert np.asarray(world.extent(includeBoundingSolid=False)) == pytest.approx(
            np.array([[-20., -10., -15.], [20., 10., 15.]]), abs=1e-6
        )


def test_failed_automatic_overlap_check_reports_saved_geometry(tmp_path, monkeypatch):
    import subprocess

    output = tmp_path / "geometry.gdml"
    output.write_text("saved")
    monkeypatch.setattr(
        cad.subprocess, "run",
        lambda *args, **kwargs: subprocess.CompletedProcess(args[0], 1, "", "missing dependency"),
    )
    with pytest.raises(RuntimeError, match="geometry was saved"):
        cad._check_repaired_geometry_overlaps(output)
    assert output.read_text() == "saved"


def test_shell_conversion_runs_real_geant4_check(tmp_path, caplog):
    import logging

    if importlib.util.find_spec("geant4_pybind") is None:
        pytest.skip("geant4_pybind is not installed")
    step = tmp_path / "shells.step"
    output = tmp_path / "shells.gdml"
    _write_step_with_shells(step)
    caplog.set_level(logging.INFO, logger="cad_g4_conv_mod")
    cad.convert_step_to_gdml(step, output, approximate_open_shells=True)
    assert output.exists()
    assert "Geant4 detected no overlaps in the sampled points" in caplog.text


@pytest.mark.parametrize("case", ["clean", "sibling", "world"])
def test_geant4_overlap_checker_uses_exported_world(tmp_path, caplog, case):
    if importlib.util.find_spec("geant4_pybind") is None:
        pytest.skip("geant4_pybind is not installed")
    g4 = pyg4ometry.geant4
    registry = g4.Registry()
    world = g4.LogicalVolume(g4.solid.Box("world_s", 40, 40, 40, registry),
                             "G4_AIR", "world", registry)
    child = g4.LogicalVolume(g4.solid.Box("child_s", 10, 10, 10, registry),
                             "G4_Al", "child", registry)
    g4.PhysicalVolume([0, 0, 0], [0, 0, 0], child, "first", world, registry)
    position = {"clean": 12, "sibling": 5, "world": 25}[case]
    g4.PhysicalVolume([0, 0, 0], [position, 0, 0], child, "second", world, registry)
    registry.setWorld(world)
    path = tmp_path / "geometry.gdml"
    writer = pyg4ometry.gdml.Writer()
    writer.addDetector(registry)
    writer.write(str(path))

    cad._check_repaired_geometry_overlaps(path)
    if case == "sibling":
        assert "Geant4 found overlaps" in caplog.text
        assert "first" in caplog.text and "second" in caplog.text
    elif case == "world":
        assert "Geant4 found overlaps" in caplog.text
        assert "mother volume" in caplog.text.lower()
    else:
        assert "Geant4 found overlaps" not in caplog.text


@pytest.mark.parametrize("hierarchy", [True, False])
def test_step_skips_open_components_without_affecting_center(tmp_path, caplog, hierarchy):
    step = tmp_path / "open.step"
    output = tmp_path / "open.gdml"
    _write_step_with_open_component(step)
    cad.convert_step_to_gdml(step, output, center_origin=True, use_hierarchy=hierarchy)

    world = pyg4ometry.gdml.Reader(str(output)).getRegistry().getWorldVolume()
    assert len(world.daughterVolumes) == 1
    assert world.daughterVolumes[0].position.eval() == pytest.approx([-5., -10., -15.])
    half_size = np.array([5.5, 11., 16.5] if hierarchy else [6., 12., 18.])
    assert np.asarray(world.extent(includeBoundingSolid=True)) == pytest.approx(
        np.array([-half_size, half_size])
    )
    if hierarchy:
        assert len(world.daughterVolumes[0].logicalVolume.daughterVolumes) == 1
        assert "contains no closed solids" in caplog.text
    else:
        assert "Skipping standalone faces or shells" in caplog.text


@pytest.mark.parametrize("hierarchy", [True, False])
def test_step_with_only_open_components_fails(tmp_path, hierarchy):
    step = tmp_path / "open_only.step"
    output = tmp_path / "open_only.gdml"
    _write_step_with_open_component(step, include_solid=False)
    with pytest.raises(ValueError, match="no closed solids"):
        cad.convert_step_to_gdml(step, output, use_hierarchy=hierarchy)
    assert not output.exists()


def test_stl_step_follows_references_and_includes_unmatched_mesh(tmp_path, caplog):
    step = tmp_path / "assembly.step"
    output = tmp_path / "assembly.gdml"
    _write_step(step)
    cube = trimesh.creation.box(extents=(2., 4., 6.))
    cube.apply_translation((20., 30., 40.))
    cube.export(str(tmp_path / "solid.stl"))
    cube.export(str(tmp_path / "missing.stl"))

    placements = cad._extract_step_placements(step)
    assert placements["solid"]["tra"] == [0., 0., 0.]
    cad.convert_stl_to_gdml(tmp_path, step, output, center_origin=False)
    assert "No STEP name match for STL missing.stl" in caplog.text
    assert "No STEP name match for STL solid.stl" not in caplog.text

    world = pyg4ometry.gdml.Reader(str(output)).getRegistry().getWorldVolume()
    assert len(world.daughterVolumes) == 2
    for pv in world.daughterVolumes:
        assert pv.position.eval() == pytest.approx([0., 0., 0.])
        assert pv.rotation.eval() == pytest.approx([0., 0., 0.])
        assert np.asarray(pv.logicalVolume.extent(includeBoundingSolid=True)) == pytest.approx(
            np.array([[19., 28., 37.], [21., 32., 43.]])
        )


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
        vertices = np.array(list(itertools.product((0., 10.), (0., 20.), (0., 30.))))
        copies = []
        for placement in root.daughterVolumes:
            rotation = pyg4ometry.transformation.tbxyz2matrix(placement.rotation.eval())
            copies.append(vertices @ np.linalg.inv(rotation).T + placement.position.eval()
                          + root_placement.position.eval())
        vertices = np.concatenate(copies)
        extent = np.array([vertices.min(axis=0), vertices.max(axis=0)])
        expected = np.asarray([[-35, -10, -15], [35, 10, 15]] if center else [[0, 0, 0], [70, 20, 30]])
        assert extent == pytest.approx(expected, abs=1e-10)
        world_bounds = np.asarray(world.extent(includeBoundingSolid=True))
        assert np.all(world_bounds[0] < np.asarray(extent)[0])
        assert np.all(world_bounds[1] > np.asarray(extent)[1])


@pytest.mark.parametrize("center", [False, True])
def test_nested_step_rotations_match_physical_placements(tmp_path, center):
    step = tmp_path / "rotated.step"
    output = tmp_path / "rotated.gdml"
    _write_step(step, nested_rotation=True)
    reg = cad.convert_step_to_gdml(step, output, center_origin=center)
    loaded = pyg4ometry.gdml.Reader(str(output)).getRegistry()

    for registry in (reg, loaded):
        root = registry.getWorldVolume().daughterVolumes[0]
        outer = max(root.logicalVolume.daughterVolumes, key=lambda pv: pv.position.eval()[0])
        inner = outer.logicalVolume.daughterVolumes[0]
        point = np.array([1., 2., 3.])
        for placement in (inner, outer, root):
            rotation = pyg4ometry.transformation.tbxyz2matrix(placement.rotation.eval())
            point = np.linalg.inv(rotation) @ point + placement.position.eval()
        assert point == pytest.approx(np.array([65., 7., 1.]) + root.position.eval())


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


@pytest.mark.parametrize("center", [False, True])
def test_flat_mode_remains_explicit(tmp_path, center):
    step = tmp_path / "assembly.step"
    output = tmp_path / "flat.gdml"
    _write_step(step)
    reg = cad.convert_step_to_gdml(step, output, use_hierarchy=False, center_origin=center)
    loaded = pyg4ometry.gdml.Reader(str(output)).getRegistry()
    for registry in (reg, loaded):
        world = registry.getWorldVolume()
        assert len(world.daughterVolumes) == 1
        assert world.daughterVolumes[0].logicalVolume.solid.type == "TessellatedSolid"
        assert not world.daughterVolumes[0].logicalVolume.daughterVolumes
        bounds = np.asarray(world.extent(includeBoundingSolid=True))
        geometry = np.asarray(world.extent(includeBoundingSolid=False))
        assert np.all(bounds[0] < geometry[0])
        assert np.all(bounds[1] > geometry[1])
