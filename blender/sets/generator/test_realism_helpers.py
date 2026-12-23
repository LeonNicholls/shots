"""Unit tests for Phase P1 Step 5 realism helpers, catalog scale overrides, and CatalogLinter.

Runs in pure Python (no Blender binary required) via a lightweight mock `bpy` / `mathutils` harness.
"""

import math
import os
import sys
import tempfile
import types
import unittest
from unittest import mock

GENERATOR_DIR = os.path.dirname(os.path.abspath(__file__))
if GENERATOR_DIR not in sys.path:
    sys.path.insert(0, GENERATOR_DIR)

from catalog_lint import CatalogLinter


class _FakeVec3:
    def __init__(self, xyz=(0.0, 0.0, 0.0)):
        vals = list(xyz)
        self.x = float(vals[0]) if len(vals) > 0 else 0.0
        self.y = float(vals[1]) if len(vals) > 1 else 0.0
        self.z = float(vals[2]) if len(vals) > 2 else 0.0

    def __iter__(self):
        yield self.x
        yield self.y
        yield self.z

    def __getitem__(self, idx):
        return (self.x, self.y, self.z)[idx]

    def __setitem__(self, idx, val):
        if idx == 0:
            self.x = float(val)
        elif idx == 1:
            self.y = float(val)
        elif idx == 2:
            self.z = float(val)

    @property
    def length(self):
        return math.sqrt(self.x ** 2 + self.y ** 2 + self.z ** 2)

    def __sub__(self, other):
        return _FakeVec3((self.x - other.x, self.y - other.y, self.z - other.z))

    def to_track_quat(self, _track="-Z", _up="Y"):
        horiz = math.hypot(self.x, self.y)
        rx = math.atan2(horiz, -self.z) if (horiz > 1e-6 or abs(self.z) > 1e-6) else 0.0
        rz = math.atan2(-self.x, self.y) if horiz > 1e-6 else 0.0
        euler = (rx, 0.0, rz)
        return types.SimpleNamespace(to_euler=lambda: euler)


class _FakeMat4:
    def __init__(self, obj=None):
        self._obj = obj

    def identity(self):
        return self

    def _world_translation_and_scale(self):
        if self._obj is None:
            return (0.0, 0.0, 0.0), (1.0, 1.0, 1.0)
        chain = []
        cur = self._obj
        while cur is not None:
            chain.append(cur)
            cur = getattr(cur, "parent", None)
        wx = wy = wz = 0.0
        wsx = wsy = wsz = 1.0
        for node in reversed(chain):
            lx, ly, lz = node.location
            sx, sy, sz = node.scale
            wx += lx * wsx
            wy += ly * wsy
            wz += lz * wsz
            wsx *= sx
            wsy *= sy
            wsz *= sz
        return (wx, wy, wz), (wsx, wsy, wsz)

    def to_translation(self):
        if self._obj is not None:
            t, _ = self._world_translation_and_scale()
            return _FakeVec3(t)
        return _FakeVec3((0.0, 0.0, 0.0))

    def __matmul__(self, vec):
        if self._obj is not None:
            (wx, wy, wz), (wsx, wsy, wsz) = self._world_translation_and_scale()
            return _FakeVec3((vec.x * wsx + wx, vec.y * wsy + wy, vec.z * wsz + wz))
        return _FakeVec3(vec)


class _FakeSocket:
    def __init__(self, name, default_value=0.0):
        self.name = name
        self.default_value = default_value
        self.links = []

    @property
    def is_linked(self):
        return len(self.links) > 0


class _FakeSocketMap(dict):
    def __getitem__(self, key):
        if isinstance(key, int):
            keys = list(self.keys())
            while len(keys) <= key:
                s_name = f"Socket_{len(keys)}"
                super().__setitem__(s_name, _FakeSocket(s_name))
                keys = list(self.keys())
            return super().__getitem__(keys[key])
        if key not in self:
            default = (0.5, 0.5, 0.5, 1.0) if "Color" in str(key) else 0.0
            super().__setitem__(key, _FakeSocket(key, default))
        return super().__getitem__(key)


class _FakeRampElement:
    def __init__(self, position=0.0, color=(0.0, 0.0, 0.0, 1.0)):
        self.position = position
        self.color = color


class _FakeRampElements(list):
    def new(self, position):
        el = _FakeRampElement(position)
        self.append(el)
        return el


class _FakeNode:
    _NODE_TYPE_MAP = {
        "ShaderNodeBsdfPrincipled": ("Principled BSDF", "BSDF_PRINCIPLED"),
        "ShaderNodeOutputMaterial": ("Material Output", "OUTPUT_MATERIAL"),
    }

    def __init__(self, bl_idname):
        default_name, ntype = self._NODE_TYPE_MAP.get(bl_idname, (bl_idname, bl_idname.upper()))
        self.bl_idname = bl_idname
        self.name = default_name
        self.type = ntype
        self.inputs = _FakeSocketMap()
        self.outputs = _FakeSocketMap()
        if bl_idname == "ShaderNodeBsdfPrincipled":
            for sock_name, dval in (
                ("Base Color", (0.8, 0.8, 0.8, 1.0)),
                ("Roughness", 0.5),
                ("Metallic", 0.0),
                ("IOR", 1.45),
                ("Alpha", 1.0),
                ("Coat Weight", 0.0),
                ("Coat Roughness", 0.03),
                ("Transmission Weight", 0.0),
                ("Emission Color", (0.0, 0.0, 0.0, 1.0)),
                ("Emission Strength", 0.0),
                ("Normal", (0.0, 0.0, 1.0)),
            ):
                self.inputs[sock_name] = _FakeSocket(sock_name, dval)
        self.color_ramp = types.SimpleNamespace(
            elements=_FakeRampElements([_FakeRampElement(0.0), _FakeRampElement(1.0)])
        )
        self.image = None


class _FakeLink:
    def __init__(self, from_socket, to_socket):
        self.from_socket = from_socket
        self.to_socket = to_socket


class _FakeNodeList(list):
    def new(self, bl_idname):
        node = _FakeNode(bl_idname)
        self.append(node)
        return node

    def get(self, name):
        for n in self:
            if n.name == name:
                return n
        return None


class _FakeLinkList(list):
    def new(self, from_socket, to_socket):
        lnk = _FakeLink(from_socket, to_socket)
        to_socket.links.append(lnk)
        self.append(lnk)
        return lnk

    def remove(self, lnk):
        if lnk in lnk.to_socket.links:
            lnk.to_socket.links.remove(lnk)
        super().remove(lnk)


class _FakeMaterial(dict):
    def __init__(self, name):
        super().__init__()
        self.name = name
        self.use_nodes = True
        self.node_tree = types.SimpleNamespace(nodes=_FakeNodeList(), links=_FakeLinkList())

    def __bool__(self):
        return True

    __hash__ = object.__hash__
    __eq__ = object.__eq__


class _FakeObject(dict):
    def __init__(self, name, data=None, obj_registry=None):
        super().__init__()
        self._name = name
        self._registry = obj_registry
        self.data = data
        self.type = "EMPTY" if data is None else getattr(data, "_obj_type", "MESH")
        self._location = _FakeVec3((0.0, 0.0, 0.0))
        self._rotation_euler = _FakeVec3((0.0, 0.0, 0.0))
        self._scale = _FakeVec3((1.0, 1.0, 1.0))
        self.parent = None
        self.users_collection = []
        self.hide_render = False
        self.hide_viewport = False
        self.use_fake_user = False
        self.empty_display_type = "PLAIN_AXES"
        self.matrix_parent_inverse = _FakeMat4()
        self.matrix_world = _FakeMat4(self)
        self.dimensions = (1.0, 1.0, 1.0)
        self.bound_box = [
            (-0.5, -0.5, -0.5),
            (0.5, -0.5, -0.5),
            (0.5, 0.5, -0.5),
            (-0.5, 0.5, -0.5),
            (-0.5, -0.5, 0.5),
            (0.5, -0.5, 0.5),
            (0.5, 0.5, 0.5),
            (-0.5, 0.5, 0.5),
        ]

    def __bool__(self):
        return True

    __hash__ = object.__hash__
    __eq__ = object.__eq__

    @property
    def name(self):
        return self._name

    @name.setter
    def name(self, new_name):
        if self._registry is not None and self._name in self._registry._by_name:
            del self._registry._by_name[self._name]
            self._registry._by_name[new_name] = self
        self._name = new_name

    @property
    def location(self):
        return self._location

    @location.setter
    def location(self, val):
        self._location = _FakeVec3(val)

    @property
    def rotation_euler(self):
        return self._rotation_euler

    @rotation_euler.setter
    def rotation_euler(self, val):
        self._rotation_euler = _FakeVec3(val)

    @property
    def scale(self):
        return self._scale

    @scale.setter
    def scale(self, val):
        self._scale = _FakeVec3(val)

    @property
    def children(self):
        if self._registry is None:
            return []
        return [o for o in self._registry if o.parent is self]

    @property
    def children_recursive(self):
        out = []
        for ch in self.children:
            out.append(ch)
            out.extend(ch.children_recursive)
        return out

    def select_set(self, _flag):
        return None


class _FakeCollectionObjects:
    def __init__(self, coll):
        self._coll = coll
        self._items = []

    def link(self, obj):
        if obj not in self._items:
            self._items.append(obj)
        if self._coll not in obj.users_collection:
            obj.users_collection.append(self._coll)

    def unlink(self, obj):
        if obj in self._items:
            self._items.remove(obj)
        if self._coll in obj.users_collection:
            obj.users_collection.remove(self._coll)

    def __contains__(self, item):
        name = item if isinstance(item, str) else item.name
        return any(o.name == name for o in self._items)

    def __iter__(self):
        return iter(self._items)


class _FakeCollection:
    def __init__(self, name):
        self.name = name
        self.objects = _FakeCollectionObjects(self)
        self.children = types.SimpleNamespace(link=lambda c: None)
        self.hide_render = False
        self.hide_viewport = False

    @property
    def all_objects(self):
        return list(self.objects)


class _FakeNamedStore:
    def __init__(self, factory):
        self._factory = factory
        self._by_name = {}

    def new(self, name, *args, **kwargs):
        item = self._factory(name, *args, **kwargs)
        self._by_name[item.name] = item
        return item

    def get(self, name):
        return self._by_name.get(name)

    def keys(self):
        return list(self._by_name.keys())

    def __getitem__(self, name):
        return self._by_name[name]

    def __iter__(self):
        return iter(list(self._by_name.values()))


def _build_fake_bpy_env():
    fake_bpy = types.ModuleType("bpy")
    fake_mathutils = types.ModuleType("mathutils")
    fake_mathutils.Vector = _FakeVec3

    objects_store = _FakeNamedStore(lambda name, data=None: _FakeObject(name, data, objects_store))
    materials_store = _FakeNamedStore(lambda name: _FakeMaterial(name))
    collections_store = _FakeNamedStore(lambda name: _FakeCollection(name))
    images_store = _FakeNamedStore(
        lambda name: types.SimpleNamespace(
            name=name,
            filepath="",
            colorspace_settings=types.SimpleNamespace(name="sRGB"),
        )
    )
    images_store.load = lambda path, check_existing=True: images_store.new(os.path.basename(path))

    scene_coll = _FakeCollection("Scene Collection")
    scene = types.SimpleNamespace(
        collection=scene_coll,
        world=None,
        camera=None,
        cycles=types.SimpleNamespace(transparent_max_bounces=8),
    )
    context = types.SimpleNamespace(
        scene=scene,
        collection=scene_coll,
        active_object=None,
        selected_objects=[],
        view_layer=types.SimpleNamespace(
            update=lambda: None,
            objects=types.SimpleNamespace(active=None),
        ),
    )

    def _make_unit_cube_geom():
        verts = [
            types.SimpleNamespace(co=_FakeVec3(xyz))
            for xyz in (
                (-0.5, -0.5, -0.5),
                (0.5, -0.5, -0.5),
                (0.5, 0.5, -0.5),
                (-0.5, 0.5, -0.5),
                (-0.5, -0.5, 0.5),
                (0.5, -0.5, 0.5),
                (0.5, 0.5, 0.5),
                (-0.5, 0.5, 0.5),
            )
        ]
        face_specs = (
            ((1.0, 0.0, 0.0), (1, 2, 6, 5)),
            ((-1.0, 0.0, 0.0), (0, 4, 7, 3)),
            ((0.0, 1.0, 0.0), (2, 3, 7, 6)),
            ((0.0, -1.0, 0.0), (0, 1, 5, 4)),
            ((0.0, 0.0, 1.0), (4, 5, 6, 7)),
            ((0.0, 0.0, -1.0), (0, 3, 2, 1)),
        )
        loops = []
        polys = []
        for nrm, v_tup in face_specs:
            l_ids = []
            for vi in v_tup:
                li = len(loops)
                loops.append(types.SimpleNamespace(index=li, vertex_index=vi))
                l_ids.append(li)
            polys.append(
                types.SimpleNamespace(
                    normal=_FakeVec3(nrm),
                    vertices=v_tup,
                    loop_indices=tuple(l_ids),
                    material_index=0,
                )
            )
        return verts, polys, loops

    def _spawn_mesh(prefix):
        if prefix == "Cube":
            verts, polys, loops = _make_unit_cube_geom()
        else:
            verts, polys, loops = [], [], []

        def _new_uv_layer(name="UVMap"):
            layer = types.SimpleNamespace(
                name=name,
                data=[types.SimpleNamespace(uv=(0.0, 0.0)) for _ in range(len(loops))],
            )
            uv_layers.active = layer
            return layer

        uv_layers = types.SimpleNamespace(active=None, new=_new_uv_layer)
        mesh_data = types.SimpleNamespace(
            _obj_type="MESH",
            materials=[],
            uv_layers=uv_layers,
            vertices=verts,
            polygons=polys,
            loops=loops,
        )
        obj = objects_store.new(f"{prefix}_{len(objects_store.keys())}", mesh_data)
        scene_coll.objects.link(obj)
        context.active_object = obj
        return {"FINISHED"}

    cameras_store = _FakeNamedStore(
        lambda name: types.SimpleNamespace(name=name, _obj_type="CAMERA", lens=50.0)
    )
    lights_store = _FakeNamedStore(
        lambda name, ltype="POINT": types.SimpleNamespace(name=name, _obj_type="LIGHT", type=ltype, energy=10.0)
    )

    fake_bpy.data = types.SimpleNamespace(
        objects=objects_store,
        materials=materials_store,
        collections=collections_store,
        images=images_store,
        cameras=cameras_store,
        lights=lights_store,
        filepath="",
    )
    fake_bpy.context = context
    fake_bpy.path = types.SimpleNamespace(abspath=lambda p: p.replace("//", ""))
    fake_bpy.ops = types.SimpleNamespace(
        mesh=types.SimpleNamespace(
            primitive_cube_add=lambda size=1.0, **kw: _spawn_mesh("Cube"),
            primitive_cylinder_add=lambda radius=1.0, depth=2.0, **kw: _spawn_mesh("Cylinder"),
            select_all=lambda **kw: {"FINISHED"},
        ),
        object=types.SimpleNamespace(
            select_all=lambda **kw: {"FINISHED"},
            transform_apply=lambda **kw: {"FINISHED"},
            mode_set=lambda **kw: {"FINISHED"},
        ),
        uv=types.SimpleNamespace(smart_project=lambda **kw: {"FINISHED"}),
        import_scene=types.SimpleNamespace(gltf=lambda filepath="": _spawn_mesh("GLTFMesh")),
    )
    return fake_bpy, fake_mathutils


class TestCatalogLinterAndScaleOverrides(unittest.TestCase):
    """Verifies CatalogLinter approved compound builders and catalog scale metadata."""

    def test_approved_compound_builders_do_not_trigger_linter_warnings(self):
        linter = CatalogLinter()
        src = """
def add_institutional_metal_chair(name, loc):
    cube(f"{name}_SeatPan", (0, 0, 0.45), (0.45, 0.44, 0.036))
    cylinder(f"{name}_ChairLeg", (0.2, 0.2, 0.22), 0.013, 0.44)

def add_interrogation_table(name, loc):
    cube(f"{name}_TableTop", (0, 0, 0.75), (1.5, 0.85, 0.038))
"""
        errors, warnings = linter.lint_source(src)
        self.assertEqual(errors, [])
        self.assertEqual(warnings, [])

    def test_raw_chair_primitive_in_agent_script_recommends_institutional_builder(self):
        linter = CatalogLinter()
        errors, warnings = linter.lint_source('cube("Suspect_Chair", (0, 0, 0.45), (0.45, 0.45, 0.45))\n')
        self.assertEqual(warnings, [])
        self.assertEqual(len(errors), 1)
        self.assertEqual(errors[0]["type"], "CATALOG_PRIMITIVE_ERROR")
        self.assertIn("add_institutional_metal_chair()", errors[0]["message"])


class TestSceneLibRealismHelpers(unittest.TestCase):
    """Tests Step 5 materials, compound institutional furniture, document textures, and dynamic props."""

    @classmethod
    def setUpClass(cls):
        cls.fake_bpy, cls.fake_mathutils = _build_fake_bpy_env()
        cls._mod_patcher = mock.patch.dict(
            sys.modules,
            {"bpy": cls.fake_bpy, "mathutils": cls.fake_mathutils},
        )
        cls._mod_patcher.start()
        sys.modules.pop("scene_lib", None)
        import scene_lib as sl
        cls.sl = sl

    @classmethod
    def tearDownClass(cls):
        sys.modules.pop("scene_lib", None)
        cls._mod_patcher.stop()

    def test_document_textures_render_legible_content_across_types(self):
        from PIL import Image as PILImage

        with tempfile.TemporaryDirectory() as tmpdir:
            for dtype, expected_size in (("form", (768, 1024)), ("notice", (768, 1024)), ("tag", (768, 384))):
                out = os.path.join(tmpdir, f"doc_{dtype}.png")
                returned = self.sl.generate_document_texture(
                    out,
                    title=f"TEST {dtype.upper()}",
                    lines=["LINE ONE", "LINE TWO"],
                    doc_type=dtype,
                )
                self.assertEqual(returned, out)
                self.assertTrue(os.path.exists(out))
                with PILImage.open(out) as img:
                    self.assertEqual(img.size, expected_size)
                    extrema = img.getextrema()
                    # Ensure ink + paper contrast exists (non-blank image)
                    self.assertGreater(extrema[0][1] - extrema[0][0], 100)

                paper_mat = self.sl.printed_paper_mat(f"Mat_{dtype}", out)
                bsdf = paper_mat.node_tree.nodes.get("Principled BSDF")
                self.assertAlmostEqual(bsdf.inputs["Roughness"].default_value, 0.78)
                self.assertEqual(bsdf.inputs["Metallic"].default_value, 0.0)

    def test_catalog_recommended_scale_and_import_glb_auto_scaling(self):
        import json
        from pathlib import Path

        meta_chair = self.sl.get_catalog_asset_entry("dark_wood_chair.glb")
        self.assertIsNone(meta_chair.get("recommended_scale"))
        meta_plastic = self.sl.get_catalog_asset_entry("plastic_chair.glb")
        self.assertAlmostEqual(meta_plastic.get("recommended_scale"), 0.056)
        meta_vend = self.sl.get_catalog_asset_entry("vending_machine.glb")
        self.assertAlmostEqual(meta_vend.get("recommended_scale"), 0.01)

        cat_path = Path(GENERATOR_DIR).parent.parent / "assets" / "asset_catalog.json"
        cat_data = json.loads(cat_path.read_text(encoding="utf-8"))
        items = cat_data if isinstance(cat_data, list) else cat_data.get("assets", [])
        for entry in items:
            if isinstance(entry, dict) and entry.get("recommended_scale") and entry.get("category") in ("seating", "table", "furniture"):
                dims = entry.get("dimensions_m", [0.0, 0.0, 0.0])
                eff_max = max(float(d) * float(entry["recommended_scale"]) for d in dims)
                self.assertGreaterEqual(eff_max, 0.25, f"Stale minifying recommended_scale on {entry.get('filename')}")

        with tempfile.TemporaryDirectory() as tmpdir:
            dummy_glb = os.path.join(tmpdir, "plastic_chair.glb")
            with open(dummy_glb, "wb") as f:
                f.write(b"glTF")
            with mock.patch.object(self.sl, "get_assets_dir", return_value=tmpdir):
                auto_scaled = self.sl.import_glb_asset("plastic_chair.glb", "Chair_Auto", (0, 0, 0), scale=1.0)
                self.assertAlmostEqual(auto_scaled.scale.x, 0.056)
                explicit_scaled = self.sl.import_glb_asset("plastic_chair.glb", "Chair_Explicit", (1, 0, 0), scale=0.25)
                self.assertAlmostEqual(explicit_scaled.scale.x, 0.25)

    def test_two_way_mirror_grouted_tile_and_weathering_shaders(self):
        mirror = self.sl.two_way_mirror_mat("Mat_ObsMirror")
        self.assertTrue(mirror.get("is_two_way_mirror"))
        m_bsdf = mirror.node_tree.nodes.get("Principled BSDF")
        self.assertAlmostEqual(m_bsdf.inputs["Metallic"].default_value, 0.68)
        self.assertTrue(m_bsdf.inputs["Roughness"].is_linked)

        tile = self.sl.grouted_tile_mat("Mat_FloorTile", tile_size_m=0.25)
        brick = tile.node_tree.nodes.get("Tile_BrickGrid")
        self.assertIsNotNone(brick)
        self.assertAlmostEqual(brick.inputs["Scale"].default_value, 4.0)
        t_bsdf = tile.node_tree.nodes.get("Principled BSDF")
        self.assertTrue(t_bsdf.inputs["Normal"].is_linked)

        wall_m = self.sl.mat("Mat_InstitutionalWall", (0.55, 0.56, 0.53, 1.0), rough=0.72)
        self.sl.apply_architectural_weathering(wall_m, floor_z=0.0, ceiling_z=3.18)
        node_count_once = len(wall_m.node_tree.nodes)
        self.assertIsNotNone(wall_m.node_tree.nodes.get("Weathering_AO"))
        self.assertIsNotNone(wall_m.node_tree.nodes.get("Weathering_HeightRamp"))
        # Idempotent on repeated application
        self.sl.apply_architectural_weathering(wall_m, floor_z=0.0, ceiling_z=3.18)
        self.assertEqual(len(wall_m.node_tree.nodes), node_count_once)

    def test_institutional_furniture_door_zone_binding_and_dynamic_props(self):
        cols = self.sl.setup_collections()
        self.assertIn("08_Dynamic_Props", cols)

        table = self.sl.add_interrogation_table("Holding_Table", (0.0, 0.0, 0.0))
        self.assertAlmostEqual(table["surface_top_z"], 0.75)
        self.assertTrue(any("CenterAnchorPlate" in ch.name for ch in table.children))

        chair = self.sl.add_institutional_metal_chair("Detainee_Chair", (0.0, 1.0, 0.0), face_target=(0.0, 0.0, 0.0))
        self.assertAlmostEqual(chair["seat_pan_z"], 0.46)
        self.assertEqual(chair["front_axis"], "-Y")
        # Chair at (0, +1) facing (0, 0) South -> yaw=0.0, backrest at local +Y (away from table)
        self.assertAlmostEqual(chair.rotation_euler.z, 0.0, places=4)
        backrest = next(ch for ch in chair.children if "BackrestPad" in ch.name)
        self.assertGreater(backrest.location.y, 0.0)

        door = self.sl.add_door("Security_Door", (0.0, -3.88, 0.0), normal=(0, 1, 0), door_style="commercial_steel")
        child_names = [ch.name for ch in door.children]
        self.assertTrue(any("VisionLite_Glass" in n for n in child_names))
        self.assertTrue(any("HydraulicCloser" in n for n in child_names))
        self.assertFalse(any("HeaderPediment" in n for n in child_names))

        # Double door: both leaves have rotation_z=0.0, _Leaf_Right mirrors X scale, center astragal present
        import_calls = []
        def _fake_import(**kwargs):
            import_calls.append(kwargs)
            emp = self.sl.add_empty(kwargs["name"], kwargs["local_loc"], parent=kwargs.get("parent"), coll=cols["02_Architecture"])
            emp.rotation_euler = (0.0, 0.0, math.radians(kwargs.get("rotation_z", 0.0)))
            sc = kwargs.get("scale", 1.0)
            emp.scale = sc if isinstance(sc, tuple) else (sc, sc, sc)
            return emp

        with mock.patch.object(self.sl, "import_glb_asset", side_effect=_fake_import):
            dbl = self.sl.add_door(
                "Grand_Double",
                (0.0, -3.0, 0.0),
                normal=(0, 1, 0),
                opening_size=(1.8, 2.3),
                door_style="double",
                coll=cols["02_Architecture"],
            )
        self.assertEqual(len(import_calls), 2)
        left_call, right_call = import_calls[0], import_calls[1]
        self.assertEqual(left_call["rotation_z"], 0.0)
        self.assertEqual(right_call["rotation_z"], 0.0)
        self.assertGreater(left_call["scale"][0], 0.0)
        self.assertAlmostEqual(right_call["scale"][0], -left_call["scale"][0], places=6)
        self.assertTrue(any("CenterAstragal" in ch.name for ch in dbl.children))

        # Beamed and coffered ceilings create shell-tagged downward-normal ribs above headroom
        self.sl.add_beamed_ceiling("Ceiling_Beams", 6.0, 8.0, 3.2, coll=cols["01_Shell"])
        beam_objs = [o for o in cols["01_Shell"].objects if o.name.startswith("Ceiling_Beams_")]
        self.assertGreaterEqual(len(beam_objs), 5)
        for bo in beam_objs:
            self.assertEqual(bo["entity_kind"], "shell")
            self.assertEqual(list(bo["inward_normal"]), [0.0, 0.0, -1.0])
            self.assertGreaterEqual(float(bo.location[2]) - float(bo.scale[2]) * 0.5, 3.2 - 0.20)

        self.sl.add_coffered_ceiling("Ceiling_Coffered", 6.0, 8.0, 3.2, coll=cols["01_Shell"])
        coffer_objs = [o for o in cols["01_Shell"].objects if o.name.startswith("Ceiling_Coffered_")]
        self.assertGreaterEqual(len(coffer_objs), 8)
        for co in coffer_objs:
            self.assertEqual(co["entity_kind"], "shell")
            self.assertEqual(list(co["inward_normal"]), [0.0, 0.0, -1.0])
            self.assertGreaterEqual(float(co.location[2]) - float(co.scale[2]) * 0.5, 3.2 - 0.20)

        # Vehicle tube shell and exterior ground skirt helpers
        self.sl.add_vehicle_tube_shell("Ceiling_Tube", 3.6, 8.5, 2.4, coll=cols["01_Shell"])
        tube_objs = [o for o in cols["01_Shell"].objects if o.name.startswith("Ceiling_Tube_")]
        self.assertTrue(any("Shoulder_West" in o.name for o in tube_objs))
        self.assertTrue(any("Rib_" in o.name for o in tube_objs))
        for to in tube_objs:
            self.assertEqual(to["entity_kind"], "shell")
            self.assertEqual(list(to["inward_normal"]), [0.0, 0.0, -1.0])

        skirt = self.sl.add_exterior_ground_skirt("Exterior_Skirt", 10.0, 12.0, coll=cols["07_Exterior"])
        self.assertEqual(skirt["entity_kind"], "shell")
        self.assertLess(float(skirt.location[2]), 0.0)
        self.assertIn("Exterior_Skirt", cols["07_Exterior"].objects)

        zone = self.sl.add_empty("detainee_seat_zone", (0.0, 1.0, 0.0), coll=cols["06_Markers"])
        self.sl.bind_zone_furniture(zone, chair_obj=chair, surface_obj=table)
        self.assertEqual(zone["chair_object"], "Detainee_Chair")
        self.assertEqual(zone["surface_object"], "Holding_Table")
        self.assertAlmostEqual(zone["seat_pan_z"], 0.46)

        sheet = self.sl.cube("Confession_Sheet_Mesh", (0.0, 0.0, 0.752), (0.21, 0.297, 0.002), coll=cols["04_Furniture"])
        reg = self.sl.register_dynamic_prop("$CONFESSION_SHEET", sheet)
        self.assertEqual(reg.name, "Prop_CONFESSION_SHEET")
        self.assertEqual(reg["prop_id"], "CONFESSION_SHEET")
        self.assertTrue(reg["is_movable_prop"])
        self.assertEqual(reg["entity_kind"], "hero_prop")
        self.assertIn("Prop_CONFESSION_SHEET", cols["08_Dynamic_Props"].objects)
        self.assertNotIn("Prop_CONFESSION_SHEET", cols["04_Furniture"].objects)

    def test_entity_kind_inheritance_and_camera_passthrough_idempotency(self):
        cols = self.sl.setup_collections()
        art_root = self.sl.add_framed_art("Notice_Frame", (-2.0, 0.0, 1.4), normal=(1, 0, 0), coll=cols["04_Furniture"])
        self.assertEqual(art_root["entity_kind"], "wall_mounted")
        self.assertEqual(art_root["wall_category"], "art")
        for ch in art_root.children:
            self.assertEqual(self.sl.resolve_entity_kind(ch), "wall_mounted")

        tbl = self.sl.cube("Desk_Base", (0.0, 0.0, 0.375), (1.0, 0.8, 0.75), coll=cols["04_Furniture"], entity_kind="floor_standing")
        mug = self.sl.cube("Item_99", (0.0, 0.0, 1.2), (0.1, 0.1, 0.12), coll=cols["04_Furniture"])
        self.sl.place_on_surface(mug, tbl, (0.05, 0.0))
        self.assertEqual(mug["entity_kind"], "surface_resting")
        self.assertEqual(mug["support_object"], "Desk_Base")

        wall_m = self.sl.mat("Shared_Shell_Mat", (0.4, 0.45, 0.42, 1.0), rough=0.8)
        s_wall = self.sl.cube("South_Wall", (0.0, -2.575, 1.5), (4.3, 0.15, 3.0), wall_m, coll=cols["01_Shell"])
        self.sl.cube("North_Wall", (0.0, 2.575, 1.5), (4.3, 0.15, 3.0), wall_m, coll=cols["01_Shell"])
        self.sl.cube("Floor", (0.0, 0.0, -0.05), (4.3, 5.3, 0.1), wall_m, coll=cols["01_Shell"])
        ceil = self.sl.cube("Ceiling", (0.0, 0.0, 3.05), (4.3, 5.3, 0.1), wall_m, coll=cols["01_Shell"])

        configured = self.sl.enable_camera_backface_passthrough()
        self.assertIn("South_Wall", configured)
        self.assertIn("Ceiling", configured)
        self.assertNotIn("Floor", configured)
        self.assertEqual(s_wall["inward_normal"], [0.0, 1.0, 0.0])
        self.assertEqual(ceil["inward_normal"], [0.0, 0.0, -1.0])
        self.assertIsNotNone(wall_m.node_tree.nodes.get("Overlord_CameraPassthrough_Mix"))
        self.assertGreaterEqual(self.fake_bpy.context.scene.cycles.transparent_max_bounces, 12)

        node_count_once = len(wall_m.node_tree.nodes)
        self.sl.enable_camera_backface_passthrough()
        self.assertEqual(len(wall_m.node_tree.nodes), node_count_once)

    def test_build_room_shell_from_spec_with_doorway_aperture(self):
        spec = {
            "set_id": "customs_holding_room",
            "layout_blueprint": "police_interrogation_room",
            "dimensions_m": [4.4, 5.2, 2.9],
            "zones": [
                {"id": "detective_seat_zone", "posture": "seated", "facing": "south"},
                {"id": "suspect_seat_zone", "posture": "seated", "facing": "north"},
            ],
            "hero_props": [
                {"id": "CONFESSION_SHEET", "placement": {"type": "surface", "zone": "suspect_seat_zone"}},
                {"id": "SIGNING_PEN", "placement": {"type": "held", "character": "BEN"}},
            ],
        }
        res = self.sl.build_room_shell_from_spec(
            spec,
            apertures=[{"wall": "East", "offset": 0.8, "width": 0.95, "height": 2.15}],
            enable_breakaway=True,
        )
        self.assertEqual(res["dimensions_m"], [4.4, 5.2, 2.9])
        self.assertIn("detective_seat_zone", res["zone_markers"])
        self.assertIn("suspect_seat_zone", res["zone_markers"])
        self.assertIn("CONFESSION_SHEET", res["hero_prop_markers"])
        self.assertNotIn("SIGNING_PEN", res["hero_prop_markers"])
        self.assertIn("CAM_master_wide", res["cameras"])
        self.assertIn("CAM_master_reverse", res["cameras"])
        shell_names = [o.name for o in res["shell_objects"]]
        self.assertIn("East_Wall_LeftPier", shell_names)
        self.assertIn("East_Wall_RightPier", shell_names)
        self.assertIn("East_Wall_Lintel", shell_names)
        self.assertIsNotNone(self.fake_bpy.data.objects.get("Door_East"))

    def test_full_bleed_document_uvs_and_venv_pillow_delegation(self):
        from PIL import Image as PILImage

        cols = self.sl.setup_collections()
        art_mat = self.sl.printed_paper_mat("Mat_NoticeUV", "//textures/notice.png")
        art_root = self.sl.add_framed_art(
            "Placard_UV_Check",
            (0.0, -3.88, 1.44),
            normal=(0.0, 1.0, 0.0),
            size=(0.44, 0.56),
            art_mat=art_mat,
            coll=cols["02_Architecture"],
        )
        canvas = next(ch for ch in art_root.children if ch.name.endswith("_Canvas"))
        me = canvas.data
        uv_data = me.uv_layers.active.data
        front_poly = next(p for p in me.polygons if p.normal.y > 0.5)
        front_uvs = {}
        for li in front_poly.loop_indices:
            co = me.vertices[me.loops[li].vertex_index].co
            u, v = uv_data[li].uv
            front_uvs[(round(co.x, 2), round(co.z, 2))] = (round(u, 4), round(v, 4))
        self.assertEqual(
            front_uvs,
            {
                (0.5, -0.5): (0.0, 0.0),
                (0.5, 0.5): (0.0, 1.0),
                (-0.5, -0.5): (1.0, 0.0),
                (-0.5, 0.5): (1.0, 1.0),
            },
        )

        sheet = self.sl.cube(
            "Sheet_UV_Check",
            (0.0, 0.0, 0.76),
            (0.212, 0.302, 0.0014),
            self.sl.printed_paper_mat("Mat_SheetUV", "//textures/sheet.png"),
            coll=cols["04_Furniture"],
            unwrap=True,
        )
        s_me = sheet.data
        s_uv = s_me.uv_layers.active.data
        top_poly = next(p for p in s_me.polygons if p.normal.z > 0.5)
        top_uvs = {}
        for li in top_poly.loop_indices:
            co = s_me.vertices[s_me.loops[li].vertex_index].co
            u, v = s_uv[li].uv
            top_uvs[(round(co.x, 2), round(co.y, 2))] = (round(u, 4), round(v, 4))
        self.assertEqual(
            top_uvs,
            {
                (-0.5, -0.5): (0.0, 0.0),
                (0.5, -0.5): (1.0, 0.0),
                (0.5, 0.5): (1.0, 1.0),
                (-0.5, 0.5): (0.0, 1.0),
            },
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            out_png = os.path.join(tmpdir, "delegated_notice.png")
            with mock.patch.dict(sys.modules, {"PIL": None}), mock.patch.object(
                sys, "executable", "/opt/blender/5.3/python/bin/python3.13"
            ):
                returned = self.sl.generate_document_texture(
                    out_png,
                    title="PORT CUSTOMS - VIENNA CONSULAR RIGHTS",
                    lines=[
                        "1. RIGHT TO COUNSEL PRIOR TO CUSTODIAL QUESTIONING.",
                        "2. FOREIGN NATIONALS MAY NOTIFY CONSULAR POST.",
                    ],
                    doc_type="notice",
                )
            self.assertEqual(returned, out_png)
            self.assertTrue(os.path.isfile(out_png))
            with PILImage.open(out_png) as img:
                self.assertEqual(img.size, (768, 1024))
                extrema = img.getextrema()
                self.assertGreater(extrema[0][1] - extrema[0][0], 100)

    def test_set_scene_lighting_state_preserves_populated_rig_when_opposite_empty(self):
        fake_bpy, fake_mathutils = _build_fake_bpy_env()
        bg_node = types.SimpleNamespace(
            type="BACKGROUND",
            inputs={
                "Color": _FakeSocket("Color", (0.01, 0.015, 0.013, 1.0)),
                "Strength": _FakeSocket("Strength", 0.016),
            },
        )
        fake_bpy.context.scene.get = lambda _key, default=None: default
        fake_bpy.context.scene.world = types.SimpleNamespace(
            node_tree=types.SimpleNamespace(nodes=[bg_node])
        )

        with mock.patch.dict(sys.modules, {"bpy": fake_bpy, "mathutils": fake_mathutils}):
            sys.modules.pop("scene_lib", None)
            import scene_lib as sl
            try:
                day_col = fake_bpy.data.collections.new("Lighting_Day")
                night_col = fake_bpy.data.collections.new("Lighting_Night")
                sl.add_light("Night_Key", type="AREA", coll=night_col)

                # 1. Night has lights, Day is empty: switching to DAY must NOT hide Night or reset World
                sl.set_scene_lighting_state("DAY")
                self.assertFalse(night_col.hide_render)
                self.assertFalse(night_col.hide_viewport)
                self.assertAlmostEqual(bg_node.inputs["Strength"].default_value, 0.016)

                # 2. Switchable pair (lights in both Day and Night): DAY hides Night, NIGHT hides Day
                sl.add_light("Day_Key", type="SUN", coll=day_col)
                sl.set_scene_lighting_state("DAY")
                self.assertFalse(day_col.hide_render)
                self.assertTrue(night_col.hide_render)
                self.assertAlmostEqual(bg_node.inputs["Strength"].default_value, 1.0)

                sl.set_scene_lighting_state("NIGHT")
                self.assertTrue(day_col.hide_render)
                self.assertFalse(night_col.hide_render)
                self.assertAlmostEqual(bg_node.inputs["Strength"].default_value, 0.20)

                # 3. Symmetrical guard: Day has lights, Night is empty -> NIGHT must NOT hide Day
                night_col.objects.unlink(fake_bpy.data.objects.get("Night_Key"))
                bg_node.inputs["Strength"].default_value = 0.75
                sl.set_scene_lighting_state("NIGHT")
                self.assertFalse(day_col.hide_render)
                self.assertFalse(day_col.hide_viewport)
                self.assertAlmostEqual(bg_node.inputs["Strength"].default_value, 0.75)
            finally:
                sys.modules.pop("scene_lib", None)

    def test_place_on_surface_world_space_child_slab_and_overhang_audit(self):
        fake_bpy, fake_mathutils = _build_fake_bpy_env()
        orig_sl = sys.modules.get("scene_lib")
        with mock.patch.dict(sys.modules, {"bpy": fake_bpy, "mathutils": fake_mathutils}):
            sys.modules.pop("scene_lib", None)
            import scene_lib as sl
            try:
                cols = sl.setup_collections()
                sl.cube("Floor", (0.0, 0.0, -0.05), (4.0, 4.0, 0.1), coll=cols["01_Shell"])

                table_root = sl.add_empty("Interrogation_Table", (0.0, 0.25, 0.0), coll=cols["04_Furniture"])
                table_slab = sl.cube(
                    "Interrogation_Table_TopSlab",
                    (0.0, 0.0, 0.731),
                    (1.50, 0.85, 0.038),
                    coll=cols["04_Furniture"],
                    entity_kind="floor_standing",
                )
                table_slab.parent = table_root

                pad_mesh = sl.cube("Confession_Sheet_Mesh", (0.0, 0.0, 0.0), (0.219, 0.308, 0.010), coll=cols["04_Furniture"])
                pad = sl.register_dynamic_prop("$CONFESSION_SHEET", pad_mesh)

                # (a) Child TopSlab with local XY (0, 0) under parent table at Y=0.25 must resolve world XY (0.0, 0.07)
                sl.place_on_surface(pad, table_slab, offset_xy=(0.0, -0.18), z_padding=0.001)
                self.assertAlmostEqual(pad.location.x, 0.0, places=4)
                self.assertAlmostEqual(pad.location.y, 0.07, places=4)
                self.assertAlmostEqual(pad.location.z, 0.756, places=4)
                warnings, _ = sl.validate_scene_integrity()
                self.assertFalse(any("PROP_OVERHANG_WARNING" in w or "FLOATING_PROP_WARNING" in w for w in warnings), warnings)

                # (b) Extreme negative offset clamps inside table south edge (-0.175) respecting edge_inset=0.04
                sl.place_on_surface(pad, table_slab, offset_xy=(0.0, -0.45), z_padding=0.001)
                self.assertAlmostEqual(pad.location.y, 0.019, places=4)
                p_xy = sl.get_object_xy_bounds(pad)
                self.assertGreaterEqual(p_xy[2], -0.175 + 0.04 - 1e-4)
                warnings, _ = sl.validate_scene_integrity()
                self.assertFalse(any("PROP_OVERHANG_WARNING" in w or "FLOATING_PROP_WARNING" in w for w in warnings), warnings)

                # (c) Manual overhang past > 0.015m triggers PROP_OVERHANG_WARNING (both off-edge and mild edge overhang)
                pad.location = (0.0, -0.20, pad.location.z)
                warnings_off_edge, _ = sl.validate_scene_integrity()
                self.assertTrue(any("PROP_OVERHANG_WARNING" in w and "Prop_CONFESSION_SHEET" in w for w in warnings_off_edge), warnings_off_edge)
                self.assertTrue(any("FLOATING_PROP_WARNING" in w and "Prop_CONFESSION_SHEET" in w for w in warnings_off_edge), warnings_off_edge)

                pad.location = (0.0, -0.05, pad.location.z)
                warnings_mild, _ = sl.validate_scene_integrity()
                self.assertTrue(any("PROP_OVERHANG_WARNING" in w and "Prop_CONFESSION_SHEET" in w for w in warnings_mild), warnings_mild)

                # (d) Layer 1 (wall-flush geometry) and Layer 2 (entity_kind) exempt wall/structural fixtures
                poster_mesh = sl.cube("Fight_Poster_Mesh", (0.0, 1.98, 1.23), (0.60, 0.02, 0.85), coll=cols["04_Furniture"])
                poster_root = sl.register_dynamic_prop("$FIGHT_POSTER", poster_mesh)
                poster_root["entity_kind"] = "wall_mounted"
                sl.cube("ladder_rung_0", (1.98, 0.0, 0.28), (0.04, 0.30, 0.03), coll=cols["04_Furniture"])
                sl.cube("hose_spigot_valve", (0.0, 1.98, 0.74), (0.08, 0.04, 0.08), coll=cols["04_Furniture"])
                # Re-ground confession sheet so only wall/entity_kind exempt items remain elevated
                sl.place_on_surface(pad, table_slab, offset_xy=(0.0, -0.18), z_padding=0.001)
                warnings_wall, _ = sl.validate_scene_integrity()
                self.assertFalse(any("FLOATING_PROP_WARNING" in w for w in warnings_wall), warnings_wall)

                # (e) Open-air rooftop (no ceiling mesh) reads dimensions_m[2] from set_spec.json for light Z bounds
                import json
                with tempfile.TemporaryDirectory() as spec_tmp:
                    spec_path = os.path.join(spec_tmp, "set_spec.json")
                    with open(spec_path, "w", encoding="utf-8") as sf:
                        json.dump({"dimensions_m": [14.0, 14.0, 12.0]}, sf)
                    light_hi_ok = fake_bpy.data.objects.new(
                        "Roof_Key",
                        types.SimpleNamespace(_obj_type="LIGHT", type="AREA", energy=100.0, spot_size=1.0),
                    )
                    light_hi_ok.type = "LIGHT"
                    light_hi_ok.location = (0.0, 0.0, 8.0)
                    cols["03_Lighting"].objects.link(light_hi_ok)
                    prev_cwd = os.getcwd()
                    try:
                        os.chdir(spec_tmp)
                        w_ok, _ = sl.validate_scene_integrity()
                        self.assertFalse(any("LIGHTING_VALIDATION_WARNING" in w for w in w_ok), w_ok)

                        light_hi_ok.location = (0.0, 0.0, 13.0)
                        w_oob, _ = sl.validate_scene_integrity()
                        self.assertTrue(any("LIGHTING_VALIDATION_WARNING" in w and "12.00" in w for w in w_oob), w_oob)
                    finally:
                        os.chdir(prev_cwd)

                # (f) Wall-attached structural brace does not trigger FLOATING_PROP_WARNING; elevated Floor triggers FLOOR_DATUM_WARNING
                sl.cube("Corner_Pad_0_0", (1.96, 1.96, 1.50), (0.12, 0.12, 0.25), coll=cols["04_Furniture"])
                w_pad, _ = sl.validate_scene_integrity()
                self.assertFalse(any("FLOATING_PROP_WARNING" in w for w in w_pad), w_pad)

                floor_obj = fake_bpy.data.objects.get("Floor")
                floor_obj.location = (0.0, 0.0, 11.95)
                w_datum, _ = sl.validate_scene_integrity()
                self.assertTrue(any("FLOOR_DATUM_WARNING" in w and "12.00" in w for w in w_datum), w_datum)

                # (g) Canopy/strut/ceiling-flush or grounded-door-adjacent hardware, entity_kind wall/ceiling tags, and 01_Shell deck
                floor_obj.location = (0.0, 0.0, -0.05)
                sl.cube("Grounded_Headhouse_Door", (1.5, -1.96, 1.05), (0.9, 0.08, 2.10), coll=cols["02_Architecture"])
                sl.cube("Headhouse_Door_Canopy_Slab", (1.5, -1.96, 2.20), (1.0, 0.12, 0.08), coll=cols["02_Architecture"])
                sl.cube("Headhouse_Canopy_Strut_1", (1.5, -1.96, 2.00), (0.05, 0.10, 0.05), coll=cols["02_Architecture"])
                sl.cube("Cloudy_Water_Surface", (1.96, 1.96, 0.25), (0.25, 0.25, 0.02), coll=cols["04_Furniture"], entity_kind="wall_mounted")
                rope_m = sl.cube("Ring_Rope_Mesh", (0.0, 0.0, 1.34), (2.0, 0.03, 0.03), coll=cols["04_Furniture"])
                sl.register_dynamic_prop("$RING_ROPE", rope_m)["entity_kind"] = "wall_mounted"
                gloves_m = sl.cube("Laced_Gloves_Mesh", (0.0, 1.96, 1.38), (0.25, 0.15, 0.15), coll=cols["04_Furniture"])
                sl.register_dynamic_prop("$LACED_GLOVES", gloves_m)["entity_kind"] = "wall_mounted"
                sl.cube("Glove_Hanging", (0.4, 1.96, 0.87), (0.20, 0.15, 0.15), coll=cols["04_Furniture"])
                sl.cube("Chainlink_Diamond_Wire.001", (0.0, 1.96, 0.75), (0.02, 0.02, 1.50), coll=cols["02_Architecture"])
                sl.cube("Fence_Gloves_Clip", (0.5, 1.96, 1.24), (0.12, 0.08, 0.12), coll=cols["04_Furniture"])
                sl.cube("String_Light_Canopy", (0.0, 0.0, 2.95), (0.20, 0.20, 0.10), coll=cols["04_Furniture"], entity_kind="ceiling_mounted")
                sl.cube("Ring_Deck", (-1.0, -1.0, 0.20), (1.5, 1.5, 0.40), coll=cols["01_Shell"])
                deck_prop = sl.cube("Elevated_Toolbox", (-1.0, -1.0, 0.45), (0.3, 0.2, 0.10), coll=cols["04_Furniture"], entity_kind="surface_resting")
                deck_prop["support_object"] = "Ring_Deck"
                w_exempt, _ = sl.validate_scene_integrity()
                self.assertFalse(any("DOOR_ELEVATION_WARNING" in w for w in w_exempt), w_exempt)
                self.assertFalse(any("FLOATING_PROP_WARNING" in w for w in w_exempt), w_exempt)

                # (h) add_light(target=...) orients light toward target & open-air setup_time_of_day_lighting uses SUN + 0.30 sky
                aimed_spot = sl.add_light("Test_Spot", "SPOT", (0.0, -4.0, 3.0), target=(0.0, 0.0, 1.0), coll=cols["03_Lighting"])
                self.assertNotEqual(tuple(aimed_spot.rotation_euler), (0.0, 0.0, 0.0))

                bg_node = types.SimpleNamespace(
                    type="BACKGROUND",
                    inputs={
                        "Color": _FakeSocket("Color", (0.01, 0.01, 0.01, 1.0)),
                        "Strength": _FakeSocket("Strength", 0.01),
                    },
                )
                class _DictScene(dict):
                    def __init__(self, base):
                        super().__init__()
                        self.collection = base.collection
                        self.world = types.SimpleNamespace(node_tree=types.SimpleNamespace(nodes=[bg_node]))
                        self.camera = base.camera
                        self.cycles = base.cycles
                fake_bpy.context.scene = _DictScene(fake_bpy.context.scene)
                tod_lights = sl.setup_time_of_day_lighting(
                    [{"id": "late_afternoon_sun", "window_kelvin": 5200, "exterior": "day"}],
                    window_loc=(-7.0, 1.85, 5.0),
                    window_size=(8.0, 5.0),
                    normal=(1, 0, 0),
                    target_loc=(0.0, 0.65, 0.4),
                )
                sun_key = tod_lights["late_afternoon_sun"]
                self.assertEqual(sun_key.data.type, "SUN")
                self.assertAlmostEqual(sun_key.data.energy, 4.5)
                self.assertAlmostEqual(bg_node.inputs["Strength"].default_value, 0.30)
            finally:
                if orig_sl is not None:
                    sys.modules["scene_lib"] = orig_sl
                else:
                    sys.modules.pop("scene_lib", None)

    def test_document_texture_has_no_interrogation_defaults_and_supports_plaque(self):
        import inspect
        from PIL import Image as PILImage

        src = inspect.getsource(self.sl.generate_document_texture)
        for forbidden in (
            "ALL INTERVIEWS ARE AUDIO",
            "DETAINEES RETAIN STATUTORY RIGHT TO COUNSEL",
            "VOLUNTARY STATEMENT / WAIVER OF RIGHTS",
            "SEALED CUSTODY ITEM",
        ):
            self.assertNotIn(forbidden, src)

        with tempfile.TemporaryDirectory() as tmpdir:
            for dtype, expected_size in (
                ("notice", (768, 1024)),
                ("form", (768, 1024)),
                ("tag", (768, 384)),
                ("plaque", (768, 576)),
            ):
                out = os.path.join(tmpdir, f"neutral_{dtype}.png")
                self.sl.generate_document_texture(out, title=f"NEUTRAL {dtype.upper()}", doc_type=dtype)
                self.assertTrue(os.path.exists(out))
                with PILImage.open(out) as img:
                    self.assertEqual(img.size, expected_size)
                    extrema = img.getextrema()
                    self.assertGreater(extrema[0][1] - extrema[0][0], 40)

    def test_framed_art_rejects_flat_solid_mat_and_scales_small_frames(self):
        fake_bpy, fake_mathutils = _build_fake_bpy_env()
        orig_sl = sys.modules.get("scene_lib")
        with mock.patch.dict(sys.modules, {"bpy": fake_bpy, "mathutils": fake_mathutils}):
            sys.modules.pop("scene_lib", None)
            import scene_lib as sl
            try:
                cols = sl.setup_collections()
                brass = sl.mat("Mat_Brass", (0.72, 0.56, 0.22, 1.0), metal=1.0, rough=0.35)
                root_flat = sl.add_framed_art(
                    "Flat_Brass_Test",
                    (4.0, 0.0, 1.8),
                    normal=(-1, 0, 0),
                    size=(0.30, 0.36),
                    art_mat=brass,
                    coll=cols["02_Architecture"],
                )
                canvas_flat = fake_bpy.data.objects.get("Flat_Brass_Test_Canvas")
                self.assertIsNotNone(canvas_flat)
                # Should have fallen back to procedural art mat instead of blank brass
                self.assertEqual(canvas_flat.data.materials[0].name, "Flat_Brass_Test_ArtPrintCanvas")
                # Small 0.30x0.36 frame should not shrink canvas below ~0.16m via hardcoded 0.12 inset
                self.assertGreater(canvas_flat.dimensions[0], 0.16)
                self.assertGreater(canvas_flat.dimensions[2], 0.20)
                self.assertIsNotNone(root_flat)

                with tempfile.TemporaryDirectory() as tmpdir:
                    png_path = os.path.join(tmpdir, "plaque.png")
                    sl.generate_document_texture(
                        png_path,
                        title="PRECINCT COMMENDATION",
                        lines=["MERITORIOUS SERVICE", "NORA BRENNAN"],
                        doc_type="plaque",
                    )
                    decal_mat = sl.printed_paper_mat("Mat_Plaque_Test", png_path)
                    sl.add_framed_art(
                        "Textured_Plaque_Test",
                        (4.0, 1.0, 1.8),
                        normal=(-1, 0, 0),
                        size=(0.34, 0.38),
                        art_mat=decal_mat,
                        coll=cols["02_Architecture"],
                    )
                    canvas_decal = fake_bpy.data.objects.get("Textured_Plaque_Test_Canvas")
                    self.assertEqual(canvas_decal.data.materials[0].name, "Mat_Plaque_Test")
            finally:
                if orig_sl is not None:
                    sys.modules["scene_lib"] = orig_sl
                else:
                    sys.modules.pop("scene_lib", None)

    def test_bind_zone_furniture_uses_top_z_for_backless_stools(self):
        fake_bpy, fake_mathutils = _build_fake_bpy_env()
        orig_sl = sys.modules.get("scene_lib")
        with mock.patch.dict(sys.modules, {"bpy": fake_bpy, "mathutils": fake_mathutils}):
            sys.modules.pop("scene_lib", None)
            import scene_lib as sl
            try:
                cols = sl.setup_collections()
                stool = sl.cube("BarStool_2", (-0.15, 0.60, 0.427), (0.40, 0.40, 0.854), coll=cols["04_Furniture"])
                stool_zone = sl.add_empty("bar_stool_west_zone", (-0.15, 0.60, 0.0), coll=cols["06_Markers"])
                sl.bind_zone_furniture(stool_zone, chair_obj=stool)
                self.assertAlmostEqual(stool_zone["seat_pan_z"], 0.854, places=3)

                chair = sl.cube("DiningChair_1", (1.0, 0.0, 0.45), (0.50, 0.50, 0.90), coll=cols["04_Furniture"])
                sl.cube("DiningChair_1_Backrest", (0.0, 0.22, 0.25), (0.45, 0.05, 0.40), coll=cols["04_Furniture"], parent=chair)
                chair_zone = sl.add_empty("dining_chair_zone", (1.0, 0.0, 0.0), coll=cols["06_Markers"])
                sl.bind_zone_furniture(chair_zone, chair_obj=chair)
                self.assertAlmostEqual(chair_zone["seat_pan_z"], round(0.90 * 0.52, 3), places=3)
            finally:
                if orig_sl is not None:
                    sys.modules["scene_lib"] = orig_sl
                else:
                    sys.modules.pop("scene_lib", None)

    def test_audit_action_zone_face_lighting_detects_dark_and_topdown_zones(self):
        fake_bpy, fake_mathutils = _build_fake_bpy_env()
        orig_sl = sys.modules.get("scene_lib")
        with mock.patch.dict(sys.modules, {"bpy": fake_bpy, "mathutils": fake_mathutils}):
            sys.modules.pop("scene_lib", None)
            import scene_lib as sl
            try:
                def _make_light(name, ltype, loc, energy, color=(1.0, 0.85, 0.6), rot=(0.0, 0.0, 0.0), spot_size=1.2, spot_blend=0.3):
                    data = type("_LData", (), {
                        "type": ltype,
                        "energy": energy,
                        "color": color,
                        "spot_size": spot_size,
                        "spot_blend": spot_blend,
                    })()
                    return type("_LObj", (), {
                        "name": name,
                        "type": "LIGHT",
                        "data": data,
                        "location": loc,
                        "rotation_euler": rot,
                        "hide_render": False,
                        "users_collection": (),
                    })()

                def _make_zone(name, loc, posture="standing", facing_deg=0.0, seat_pan_z=None):
                    props = {"is_action_zone": True, "posture": posture, "facing_deg": facing_deg}
                    if seat_pan_z is not None:
                        props["seat_pan_z"] = seat_pan_z
                    return type("_ZObj", (), {
                        "name": name,
                        "location": loc,
                        "_props": props,
                        "get": lambda self, k, d=None: self._props.get(k, d),
                    })()

                door_zone = _make_zone("tavern_door_zone", (1.80, -2.72, 0.0), posture="standing", facing_deg=0.0)
                stool_zone = _make_zone("bar_stool_east_zone", (1.25, 0.60, 0.0), posture="seated", facing_deg=0.0, seat_pan_z=0.854)

                # 1. Phase 1a-2 (zero lights): no warnings
                self.assertEqual(sl.audit_action_zone_face_lighting(zones=[door_zone], lights=[]), [])

                # 2. Unlit doorway zone while bar has light -> ACTION_ZONE_DARK_FACE_WARNING
                far_light = _make_light("BarSpot", "SPOT", (-2.5, 2.5, 2.8), energy=40.0)
                dark_warns = sl.audit_action_zone_face_lighting(zones=[door_zone], lights=[far_light])
                self.assertEqual(len(dark_warns), 1)
                self.assertIn("ACTION_ZONE_DARK_FACE_WARNING", dark_warns[0])

                # 3. Steep nearly-overhead spot (high total irradiance, tiny frontal component) -> ACTION_ZONE_TOPDOWN_SHADOW_WARNING
                import math
                overhead_spot = _make_light(
                    "OverheadSpot",
                    "SPOT",
                    (1.25, 0.80, 3.05),
                    energy=550.0,
                    rot=(math.radians(-7.8), 0.0, 0.0),
                    spot_size=1.8,
                )
                top_warns = sl.audit_action_zone_face_lighting(zones=[stool_zone], lights=[overhead_spot])
                self.assertTrue(any("ACTION_ZONE_TOPDOWN_SHADOW_WARNING" in w for w in top_warns), top_warns)

                # 4. Angled motivated bounce aimed at seated face (+Y -> -Y toward stool) clears warnings
                realistic_overhead = _make_light(
                    "OverheadSpot",
                    "SPOT",
                    (1.25, 0.85, 2.85),
                    energy=140.0,
                    rot=(math.radians(-10.0), 0.0, 0.0),
                    spot_size=1.8,
                )
                angled_fill = _make_light(
                    "BarTop_Bounce_East",
                    "AREA",
                    (1.25, 1.04, 1.16),
                    energy=52.0,
                    rot=(math.radians(-135.0), 0.0, 0.0),
                )
                door_fill = _make_light(
                    "SE_Lamp_DoorSpill",
                    "POINT",
                    (2.85, -2.50, 1.55),
                    energy=52.0,
                )
                ok_warns = sl.audit_action_zone_face_lighting(
                    zones=[door_zone, stool_zone],
                    lights=[realistic_overhead, angled_fill, door_fill],
                )
                self.assertEqual(ok_warns, [])

                # 5. Open-air scene (no Ceiling) includes directional SUN in face-lighting audit
                sun_angled = _make_light(
                    "Sun_Afternoon",
                    "SUN",
                    (0.0, 0.0, 10.0),
                    energy=3.5,
                    color=(1.0, 0.85, 0.68),
                    rot=(math.radians(55.0), 0.0, 0.0),
                )
                floor_mesh = types.SimpleNamespace(name="Floor", type="MESH", users_collection=())
                ceiling_mesh = types.SimpleNamespace(name="Ceiling", type="MESH", users_collection=())
                open_air_lights = sl._collect_active_interior_lights(objects=[floor_mesh, sun_angled])
                self.assertIn(sun_angled, open_air_lights)
                self.assertEqual(
                    sl.audit_action_zone_face_lighting(zones=[door_zone], lights=open_air_lights),
                    [],
                )

                # Enclosed interior (with Ceiling) ignores SUN light
                enclosed_lights = sl._collect_active_interior_lights(
                    objects=[floor_mesh, ceiling_mesh, sun_angled]
                )
                self.assertNotIn(sun_angled, enclosed_lights)

                # SUN below horizon or near-zero energy does not mask ACTION_ZONE_DARK_FACE_WARNING
                sun_below = _make_light(
                    "Sun_BelowHorizon",
                    "SUN",
                    (0.0, 0.0, -5.0),
                    energy=3.5,
                    rot=(math.radians(120.0), 0.0, 0.0),
                )
                dark_sun_warns = sl.audit_action_zone_face_lighting(
                    zones=[door_zone],
                    lights=[far_light, sun_below],
                )
                self.assertTrue(any("ACTION_ZONE_DARK_FACE_WARNING" in w for w in dark_sun_warns))
            finally:
                if orig_sl is not None:
                    sys.modules["scene_lib"] = orig_sl
                else:
                    sys.modules.pop("scene_lib", None)

    def test_primitive_mat_aliases_and_shell_child_support_surfaces(self):
        fake_bpy, fake_mathutils = _build_fake_bpy_env()
        orig_sl = sys.modules.get("scene_lib")
        with mock.patch.dict(sys.modules, {"bpy": fake_bpy, "mathutils": fake_mathutils}):
            sys.modules.pop("scene_lib", None)
            import scene_lib as sl
            try:
                cols = sl.setup_collections()
                sl.cube("Floor", (0.0, 0.0, -0.05), (14.0, 14.0, 0.10), coll=cols["01_Shell"])

                m_steel = sl.mat("Mat_Steel_Alias", (0.4, 0.4, 0.4, 1.0))
                m_wood = sl.mat("Mat_Wood_Alias", (0.5, 0.3, 0.2, 1.0))
                m_canvas = sl.mat("Mat_Canvas_Alias", (0.7, 0.7, 0.65, 1.0))

                # 1. cube/cylinder accept mat= and material= without TypeError and assign material
                ring_root = sl.add_empty("Ring_Root", (0.0, 0.0, 0.0), coll=cols["02_Architecture"])
                ring_root["entity_kind"] = "shell"
                ring_deck = sl.cube(
                    "RingDeck",
                    (0.0, 0.0, 0.275),
                    (5.2, 5.2, 0.55),
                    parent=ring_root,
                    coll=cols["02_Architecture"],
                    mat=m_wood,
                )
                ring_post = sl.cylinder(
                    "RingPost_0",
                    (2.5, 2.5, 1.275),
                    radius=0.05,
                    depth=1.45,
                    parent=ring_root,
                    coll=cols["02_Architecture"],
                    mat=m_steel,
                )
                extra_cyl = sl.cylinder(
                    "TankRung_Alias",
                    (-2.0, 0.0, 1.0),
                    0.04,
                    0.8,
                    material=m_canvas,
                    coll=cols["02_Architecture"],
                )
                self.assertEqual(ring_deck.data.materials[0].name, "Mat_Wood_Alias")
                self.assertEqual(ring_post.data.materials[0].name, "Mat_Steel_Alias")
                self.assertEqual(extra_cyl.data.materials[0].name, "Mat_Canvas_Alias")

                # 2. Hero prop resting on RingDeck (inside entity_kind="shell" hierarchy) is grounded
                mouthguard = sl.cube(
                    "Prop_MOUTHGUARD",
                    (0.5, 0.5, 0.565),
                    (0.12, 0.08, 0.03),
                    coll=cols["08_Dynamic_Props"],
                    material=m_canvas,
                )
                mouthguard["entity_kind"] = "hero_prop"
                w_grounded, _ = sl.validate_scene_integrity()
                self.assertFalse(any("FLOATING_PROP_WARNING" in w for w in w_grounded), w_grounded)

                # 3. Prop genuinely floating 0.40m above RingDeck still triggers FLOATING_PROP_WARNING
                mouthguard.location = (0.5, 0.5, 0.965)
                w_floating, _ = sl.validate_scene_integrity()
                self.assertTrue(
                    any("FLOATING_PROP_WARNING" in w and "Prop_MOUTHGUARD" in w for w in w_floating),
                    w_floating,
                )
            finally:
                if orig_sl is not None:
                    sys.modules["scene_lib"] = orig_sl
                else:
                    sys.modules.pop("scene_lib", None)

    def test_gltf_scenerootnode_wall_overlap_no_self_collision(self):
        """Regression test: glTF internal 'GLTF_SceneRootNode' must not split child meshes like Cover_10 from Cabin_Clock."""
        fake_bpy, fake_mathutils = _build_fake_bpy_env()
        orig_sl = sys.modules.get("scene_lib")
        with mock.patch.dict(sys.modules, {"bpy": fake_bpy, "mathutils": fake_mathutils}):
            sys.modules.pop("scene_lib", None)
            import scene_lib as sl
            try:
                cols = sl.setup_collections()
                sl.cube("Floor", (0.0, 0.0, -0.05), (2.2, 2.0, 0.10), coll=cols["01_Shell"])
                sl.cube("Ceiling", (0.0, 0.0, 2.55), (2.2, 2.0, 0.10), coll=cols["01_Shell"])

                # Exact Sketchfab glTF node hierarchy:
                # Cabin_Clock -> Cabin_Clock_Model -> Sketchfab_model.001 -> root -> GLTF_SceneRootNode -> Cover_10 -> Object_14
                clock_root = sl.add_empty("Cabin_Clock", (-1.06, 0.42, 1.95), coll=cols["02_Architecture"])
                clock_root["entity_kind"] = "wall_mounted"
                clock_root["wall_category"] = "clock"
                model_node = sl.add_empty("Cabin_Clock_Model", (0.0, 0.0, 0.0), coll=cols["02_Architecture"], parent=clock_root)
                sf_node = sl.add_empty("Sketchfab_model.001", (0.0, 0.0, 0.0), coll=cols["02_Architecture"], parent=model_node)
                inner_root = sl.add_empty("root", (0.0, 0.0, 0.0), coll=cols["02_Architecture"], parent=sf_node)
                gltf_scene = sl.add_empty("GLTF_SceneRootNode", (0.0, 0.0, 0.0), coll=cols["02_Architecture"], parent=inner_root)
                cover_10 = sl.add_empty("Cover_10", (0.0, 0.0, 0.0), coll=cols["02_Architecture"], parent=gltf_scene)
                sl.cube("Object_14", (0.0, 0.0, 0.0), (0.04, 0.28, 0.28), parent=cover_10, coll=cols["02_Architecture"])

                # 1. scene_lib.validate_scene_integrity must NOT emit self-collision between Cabin_Clock and Cover_10
                warnings_sl, _ = sl.validate_scene_integrity()
                self.assertFalse(
                    any("WALL_COLLISION_WARNING" in w for w in warnings_sl),
                    f"Unexpected self WALL_COLLISION_WARNING in scene_lib: {warnings_sl}",
                )

                # 2. Genuine overlap against a separate wall-mounted sibling Frame_Art_W MUST still trigger WALL_COLLISION_WARNING
                art = sl.cube("Frame_Art_W", (-1.06, 0.40, 1.95), (0.04, 0.30, 0.38), coll=cols["02_Architecture"])
                art["entity_kind"] = "wall_mounted"

                warnings_sl_overlap, _ = sl.validate_scene_integrity()
                self.assertTrue(
                    any(
                        "WALL_COLLISION_WARNING" in w and "Cabin_Clock" in w and "Frame_Art_W" in w
                        for w in warnings_sl_overlap
                    ),
                    f"Expected real WALL_COLLISION_WARNING in scene_lib, got: {warnings_sl_overlap}",
                )
            finally:
                if orig_sl is not None:
                    sys.modules["scene_lib"] = orig_sl
                else:
                    sys.modules.pop("scene_lib", None)

    def test_hero_prop_bounds_and_wall_clip_warning(self):
        """HERO_PROP_BOUNDS_WARNING fires when a hero prop sits outside room bounds or clips a shell wall."""
        fake_bpy, fake_mathutils = _build_fake_bpy_env()
        orig_sl = sys.modules.get("scene_lib")
        with mock.patch.dict(sys.modules, {"bpy": fake_bpy, "mathutils": fake_mathutils}):
            sys.modules.pop("scene_lib", None)
            import scene_lib as sl
            try:
                cols = sl.setup_collections()
                sl.cube("Floor", (0.0, 0.0, -0.05), (2.2, 2.0, 0.10), coll=cols["01_Shell"])
                sl.cube("Ceiling", (0.0, 0.0, 2.55), (2.2, 2.0, 0.10), coll=cols["01_Shell"])
                sl.cube("Wall_East", (1.15, 0.0, 1.25), (0.10, 2.20, 2.50), coll=cols["01_Shell"])

                briefcase = sl.cube(
                    "BRIEFCASE",
                    (1.38, 0.92, 0.1865),
                    (0.45, 0.116, 0.373),
                    coll=cols["08_Dynamic_Props"],
                )
                briefcase["is_hero_prop"] = True
                briefcase["entity_kind"] = "hero_prop"

                # 1. Outside room bounds -> HERO_PROP_BOUNDS_WARNING in scene_lib
                w_out, _ = sl.validate_scene_integrity()
                self.assertTrue(any("HERO_PROP_BOUNDS_WARNING" in w and "BRIEFCASE" in w for w in w_out), w_out)

                # 2. Overlapping Wall_East (even if center inside room) -> HERO_PROP_BOUNDS_WARNING
                briefcase.location = (0.96, 0.45, 0.1865)
                briefcase.scale = (0.45, 0.116, 0.373)
                w_clip, _ = sl.validate_scene_integrity()
                self.assertTrue(any("HERO_PROP_BOUNDS_WARNING" in w and "BRIEFCASE" in w for w in w_clip), w_clip)

                # 3. Rotated thin along X, cleanly inside room bounds -> zero HERO_PROP_BOUNDS_WARNING
                briefcase.location = (0.90, 0.45, 0.1865)
                briefcase.scale = (0.116, 0.45, 0.373)
                w_ok, _ = sl.validate_scene_integrity()
                self.assertFalse(any("HERO_PROP_BOUNDS_WARNING" in w for w in w_ok), w_ok)
            finally:
                if orig_sl is not None:
                    sys.modules["scene_lib"] = orig_sl
                else:
                    sys.modules.pop("scene_lib", None)

    def test_mirror_catalog_metadata_wall_mirror_helper_and_outlet_scoping(self):
        """mirror.glb metadata and add_wall_mirror() orientation/wall_registry."""
        import json
        from pathlib import Path

        cat_path = Path(GENERATOR_DIR).parent.parent / "assets" / "asset_catalog.json"
        cat_data = json.loads(cat_path.read_text(encoding="utf-8"))
        items = cat_data if isinstance(cat_data, list) else cat_data.get("assets", [])
        mirror_entries = [i for i in items if isinstance(i, dict) and i.get("filename") == "mirror.glb"]
        self.assertEqual(len(mirror_entries), 1)
        self.assertTrue(mirror_entries[0].get("directional"))
        self.assertEqual(mirror_entries[0].get("front_axis"), "-Y")

        fake_bpy, fake_mathutils = _build_fake_bpy_env()
        orig_sl = sys.modules.get("scene_lib")
        with mock.patch.dict(sys.modules, {"bpy": fake_bpy, "mathutils": fake_mathutils}):
            sys.modules.pop("scene_lib", None)
            import scene_lib as sl
            try:
                cols = sl.setup_collections()
                sl.wall_registry.clear()
                m_brass = sl.mat("Brass_Rim", (0.75, 0.55, 0.22, 1.0), rough=0.3, metal=0.9)
                with mock.patch.object(sl, "get_assets_dir", return_value=None):
                    root = sl.add_wall_mirror(
                        "North_Beveled_Mirror",
                        (0.0, 0.96, 1.61),
                        normal=(0, -1, 0),
                        diameter=0.70,
                        frame_mat=m_brass,
                        coll=cols["04_Furniture"],
                    )
                self.assertAlmostEqual(float(root.rotation_euler[2]), math.pi, places=4)
                self.assertEqual(root.get("entity_kind"), "wall_mounted")
                self.assertEqual(root.get("wall_category"), "mirror")
                self.assertEqual(root.get("support_object"), "North")
                self.assertTrue(any(entry["name"] == "North_Beveled_Mirror" for entry in sl.wall_registry.walls["North"]))
            finally:
                if orig_sl is not None:
                    sys.modules["scene_lib"] = orig_sl
                else:
                    sys.modules.pop("scene_lib", None)

    def test_restaurant_table_catalog_scale_clarity_and_glb_children_recursive(self):
        """Verify pizzeria/checkered descriptions in asset_catalog.json."""
        import json
        from pathlib import Path

        cat_path = Path(GENERATOR_DIR).parent.parent / "assets" / "asset_catalog.json"
        cat_data = json.loads(cat_path.read_text(encoding="utf-8"))
        items = cat_data if isinstance(cat_data, list) else cat_data.get("assets", [])
        rest_tables = [i for i in items if isinstance(i, dict) and str(i.get("filename", "")).startswith("restaurant_table")]
        self.assertEqual(len(rest_tables), 3)
        for entry in rest_tables:
            desc_l = entry.get("description", "").lower()
            self.assertIn("checkered", desc_l, entry)
            self.assertIn("pizzeria", desc_l, entry)


if __name__ == "__main__":
    unittest.main()
