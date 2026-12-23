import bpy
import sys
import os

MASTER_WIDE_CAMERA_NAME = "CAM_master_wide"
AUTO_CAMERA_NAME = "CAM_auto_interior"
AUTO_CAMERA_WALL_INSET_M = 0.6  # measured from the outer face of the south wall
AUTO_CAMERA_EYE_HEIGHT_M = 1.6

def main():
    # Usage: blender -b session_scene.blend -P render_viewport.py -- <output_path> [<camera_name>]
    argv = sys.argv
    try:
        idx = argv.index("--")
        args = argv[idx+1:]
    except ValueError:
        args = []

    if not args:
        print("Error: No output path provided.")
        sys.exit(1)

    output_path = args[0]
    camera_name = args[1] if len(args) > 1 and args[1] != "" else None
    engine_req = args[2].upper() if len(args) > 2 and args[2] != "" else os.environ.get("SHOTS_RENDER_ENGINE", "").upper()

    scene = bpy.context.scene
    
    # Select camera if specified
    if camera_name:
        if camera_name in bpy.data.objects:
            cam_obj = bpy.data.objects[camera_name]
            if cam_obj.type == 'CAMERA':
                scene.camera = cam_obj
                print(f"Using camera: {camera_name}")
            else:
                print(f"Error: Object '{camera_name}' is not a camera.")
        else:
            print(f"Warning: Camera '{camera_name}' not found. Using default camera.")
    else:
        # No camera requested: prefer the set's master wide so every phase render has a comparable viewpoint.
        master = bpy.data.objects.get(MASTER_WIDE_CAMERA_NAME)
        if master is not None and master.type == 'CAMERA':
            scene.camera = master
            print(f"No camera requested. Using master wide camera: {MASTER_WIDE_CAMERA_NAME}")

    # Fallback to first camera in scene if active camera is not set
    if not scene.camera:
        cameras = [obj for obj in bpy.data.objects if obj.type == 'CAMERA']
        if cameras:
            scene.camera = cameras[0]
            print(f"Active camera not set. Using first found camera: {cameras[0].name}")
        else:
            scene.camera = _create_auto_interior_camera()
            print(f"Warning: No camera found in scene. Created interior eye-level camera '{scene.camera.name}'.")

    # Configure render engine (Cycles / Cycles-Fast for physically realistic beauty & Phase 3+ calibration, or EEVEE for early blockout)
    if engine_req in ("CYCLES", "CYCLES_FAST"):
        scene.render.engine = 'CYCLES'
        if engine_req == "CYCLES_FAST":
            scene.cycles.samples = 32
            scene.cycles.max_bounces = 4
            scene.cycles.diffuse_bounces = 2
            scene.cycles.glossy_bounces = 2
            scene.cycles.transmission_bounces = 4
        else:
            scene.cycles.samples = 64
        scene.cycles.device = 'GPU'
        try:
            cycles_prefs = bpy.context.preferences.addons['cycles'].preferences
            for compute_type in ('OPTIX', 'CUDA'):
                try:
                    cycles_prefs.compute_device_type = compute_type
                    devices = cycles_prefs.get_devices_for_type(compute_type)
                    found_gpu = False
                    for d in devices:
                        if d.type == compute_type:
                            d.use = True
                            found_gpu = True
                        else:
                            d.use = False
                    if found_gpu:
                        break
                except Exception:
                    continue
        except Exception:
            pass
        try:
            scene.cycles.use_denoising = True
            scene.cycles.denoiser = 'OPTIX'
        except Exception:
            try:
                scene.cycles.denoiser = 'OPENIMAGEDENOISE'
            except Exception:
                pass
    else:
        # Configure EEVEE for viewport rendering
        # Blender 4.2+ uses BLENDER_EEVEE (which is EEVEE-Next)
        try:
            scene.render.engine = 'BLENDER_EEVEE'
        except Exception:
            try:
                scene.render.engine = 'BLENDER_EEVEE_NEXT'
            except Exception:
                pass

        # Keep EEVEE viewport blockout/preview renders fast and lightweight on VRAM
        try:
            scene.eevee.use_raytracing = False
        except AttributeError:
            pass
        try:
            scene.eevee.use_volumetric_lighting = False
        except AttributeError:
            pass

    # Configure Color Management for AgX (fallback to Filmic)
    try:
        scene.view_settings.view_transform = 'AgX'
    except Exception:
        try:
            scene.view_settings.view_transform = 'Filmic'
        except Exception:
            pass

    # Ensure output settings are correct
    scene.render.image_settings.file_format = 'PNG'
    scene.render.filepath = output_path

    # Set render resolution to 1920x1080 if not set, or preserve scene settings
    if scene.render.resolution_x == 0 or scene.render.resolution_y == 0:
        scene.render.resolution_x = 1920
        scene.render.resolution_y = 1080

    print(f"Rendering scene from camera '{scene.camera.name}' to '{output_path}'...")
    temp_worklight = _ensure_prelighting_worklight()
    try:
        # Perform the render (with CPU fallback if GPU VRAM is exhausted)
        try:
            bpy.ops.render.render(write_still=True)
        except RuntimeError as e:
            if "out of GPU memory" in str(e) and scene.render.engine == 'CYCLES':
                print("GPU out of memory, gracefully falling back to Cycles CPU rendering...")
                scene.cycles.device = 'CPU'
                scene.cycles.samples = min(scene.cycles.samples, 32)
                bpy.ops.render.render(write_still=True)
            else:
                raise e
        print(f"RENDER_SUCCESS: {output_path}")

        # Now, render companion overview images for primary camera renders (skip auxiliary angles)
        is_aux = any(k in os.path.basename(output_path).lower() for k in ["_diag", "_rev", "diagonal", "reverse"])
        if not is_aux:
            render_overview_wireframe(output_path, engine_req=engine_req)
            render_overview_topdown(output_path, engine_req=engine_req)
            render_overview_verify(output_path)
    finally:
        _remove_prelighting_worklight(temp_worklight)


def _compute_worklight_spec(min_x, min_y, min_z, max_x, max_y, max_z):
    """Compute an interior overhead AREA worklight spec from scene mesh bounds."""
    room_w = max(2.0, max_x - min_x)
    room_d = max(2.0, max_y - min_y)
    room_h = max(2.2, max_z - min_z)
    center_z = min_z + max(1.8, min(room_h - 0.45, room_h * 0.85))
    return {
        "center": ((min_x + max_x) / 2.0, (min_y + max_y) / 2.0, center_z),
        "size": max(1.5, room_w * 0.6),
        "size_y": max(1.5, room_d * 0.6),
        "energy": max(180.0, min(1500.0, room_w * room_d * 10.0)),
        "color": (1.0, 0.98, 0.94),
    }


def _ensure_prelighting_worklight():
    """Inject an ephemeral overhead AREA worklight when the scene has zero active lights."""
    has_active_light = any(
        obj.type == 'LIGHT' and not obj.hide_render and getattr(obj.data, 'energy', 0.0) > 0.0
        for obj in bpy.data.objects
    )
    if has_active_light:
        return None

    min_x, min_y, min_z, max_x, max_y, max_z = _compute_scene_bounds()
    spec = _compute_worklight_spec(min_x, min_y, min_z, max_x, max_y, max_z)

    light_data = bpy.data.lights.new(name="TempPrelightingWorklight", type='AREA')
    light_data.shape = 'RECTANGLE'
    light_data.size = spec["size"]
    light_data.size_y = spec["size_y"]
    light_data.energy = spec["energy"]
    light_data.color = spec["color"]

    light_obj = bpy.data.objects.new(name="TempPrelightingWorklight", object_data=light_data)
    light_obj.location = spec["center"]
    bpy.context.scene.collection.objects.link(light_obj)
    print(
        f"Injected temporary pre-lighting worklight at {spec['center']} "
        f"(energy={spec['energy']:.0f}W)."
    )
    return light_obj


def _remove_prelighting_worklight(light_obj):
    """Remove the ephemeral worklight object and its datablock after rendering."""
    if light_obj is None:
        return
    light_data = getattr(light_obj, "data", None)
    try:
        bpy.data.objects.remove(light_obj, do_unlink=True)
    except Exception:
        pass
    if light_data is not None:
        try:
            bpy.data.lights.remove(light_data)
        except Exception:
            pass

def _create_auto_interior_camera():
    """Creates a temporary eye-level camera just inside the room's south wall, aimed at the room centre.

    Used before the agent has built any camera (Phase 1a-2). The previous fallback sat at (0, -8, 2), which
    is outside a typical 6-7m room and rendered the outside of the south wall.
    """
    import mathutils

    min_x, min_y, min_z, max_x, max_y, max_z = _compute_scene_bounds()
    center = mathutils.Vector(((min_x + max_x) / 2.0, (min_y + max_y) / 2.0, min_z + 1.2))
    location = mathutils.Vector((center.x, min_y + AUTO_CAMERA_WALL_INSET_M, min_z + AUTO_CAMERA_EYE_HEIGHT_M))
    cam_data = bpy.data.cameras.new(AUTO_CAMERA_NAME)
    cam_data.lens = 18.0  # wide enough to see the room from inside
    cam_obj = bpy.data.objects.new(AUTO_CAMERA_NAME, cam_data)
    cam_obj.location = location
    cam_obj.rotation_euler = (center - location).to_track_quat('-Z', 'Y').to_euler()
    bpy.context.scene.collection.objects.link(cam_obj)
    return cam_obj


def _compute_scene_bounds():
    """Compute the bounding box of all mesh objects in the scene, excluding ground/exterior."""
    import mathutils

    min_x = min_y = min_z = float('inf')
    max_x = max_y = max_z = float('-inf')

    mesh_objs = [obj for obj in bpy.data.objects if obj.type == 'MESH']
    for obj in mesh_objs:
        if "ground" in obj.name.lower() or "exterior" in obj.name.lower() or (obj.users_collection and any("exterior" in col.name.lower() for col in obj.users_collection)):
            continue
        for vertex in obj.bound_box:
            world_vertex = obj.matrix_world @ mathutils.Vector(vertex)
            min_x = min(min_x, world_vertex.x)
            min_y = min(min_y, world_vertex.y)
            min_z = min(min_z, world_vertex.z)
            max_x = max(max_x, world_vertex.x)
            max_y = max(max_y, world_vertex.y)
            max_z = max(max_z, world_vertex.z)

    if not mesh_objs or min_x == float('inf'):
        min_x, min_y, min_z = -10.0, -10.0, 0.0
        max_x, max_y, max_z = 10.0, 10.0, 5.0

    return min_x, min_y, min_z, max_x, max_y, max_z

def _setup_workbench_shading(scene, engine_req=""):
    """Switch to Workbench engine and configure shading. Returns backup dict."""
    shading = scene.display.shading
    backup = {
        'engine': scene.render.engine,
        'type': shading.type,
        'light': shading.light,
        'color_type': shading.color_type,
        'single_color': tuple(shading.single_color),
        'background_type': shading.background_type,
        'background_color': tuple(shading.background_color),
        'show_xray': shading.show_xray,
        'xray_alpha': shading.xray_alpha,
        'show_xray_wireframe': shading.show_xray_wireframe,
        'xray_alpha_wireframe': shading.xray_alpha_wireframe,
        'show_object_outline': shading.show_object_outline,
        'object_outline_color': tuple(shading.object_outline_color),
    }
    # Backup world color — Workbench headless render uses the world background
    world = scene.world
    if world:
        backup['world_color'] = tuple(world.color)
        world.color = (0.0, 0.0, 0.0)

    scene.render.engine = 'BLENDER_WORKBENCH'
    # SOLID + x-ray with white fill on black background gives high-contrast
    # wireframe-like rendering: white edges and semi-transparent white faces
    # on a pure black background.
    shading.type = 'SOLID'
    shading.light = 'FLAT'
    shading.color_type = 'SINGLE'
    shading.single_color = (1.0, 1.0, 1.0)
    shading.background_type = 'VIEWPORT'
    shading.background_color = (0.0, 0.0, 0.0)
    shading.show_xray = True
    shading.xray_alpha = 0.05
    shading.show_object_outline = True
    shading.object_outline_color = (1.0, 1.0, 1.0)

    return backup

def _restore_workbench_shading(scene, backup):
    """Restore engine and shading settings from backup dict."""
    shading = scene.display.shading
    scene.render.engine = backup['engine']
    shading.type = backup['type']
    shading.light = backup['light']
    shading.color_type = backup['color_type']
    shading.single_color = backup['single_color']
    shading.background_type = backup['background_type']
    shading.background_color = backup['background_color']
    shading.show_xray = backup['show_xray']
    shading.xray_alpha = backup['xray_alpha']
    shading.show_xray_wireframe = backup['show_xray_wireframe']
    shading.xray_alpha_wireframe = backup['xray_alpha_wireframe']
    shading.show_object_outline = backup['show_object_outline']
    shading.object_outline_color = backup['object_outline_color']
    # Restore world color if it was backed up
    if 'world_color' in backup and scene.world:
        scene.world.color = backup['world_color']

def render_overview_wireframe(main_output_path, engine_req=""):
    """Render a 3/4 angled orthographic wireframe overview of the scene."""
    import mathutils
    import math

    scene = bpy.context.scene
    orig_camera = scene.camera
    orig_filepath = scene.render.filepath

    min_x, min_y, min_z, max_x, max_y, max_z = _compute_scene_bounds()

    center_x = (min_x + max_x) / 2.0
    center_y = (min_y + max_y) / 2.0
    width = max_x - min_x
    height = max_y - min_y
    depth = max_z - min_z
    center_z = (min_z + max_z) / 2.0

    diagonal = math.sqrt(width**2 + height**2 + depth**2)
    if diagonal < 5.0:
        diagonal = 10.0

    # Place overview camera at a 3/4 angled corner offset looking down at the center
    cam_x = center_x + diagonal * 0.9
    cam_y = center_y - diagonal * 0.9
    cam_z = center_z + diagonal * 0.8

    bpy.ops.object.camera_add(location=(cam_x, cam_y, cam_z))
    temp_cam = bpy.context.active_object
    temp_cam.name = "TempOverviewCamera"
    temp_cam.data.type = 'ORTHO'
    temp_cam.data.ortho_scale = diagonal * 1.3

    direction = mathutils.Vector((center_x, center_y, center_z)) - mathutils.Vector((cam_x, cam_y, cam_z))
    rot = direction.to_track_quat('-Z', 'Y')
    temp_cam.rotation_euler = rot.to_euler()

    scene.camera = temp_cam
    backup = _setup_workbench_shading(scene, engine_req=engine_req)

    # Hide ceiling objects so wireframe shows the room contents
    hidden_objects = []
    for obj in bpy.data.objects:
        if obj.type != 'MESH':
            continue
        name_lower = obj.name.lower()
        in_shell = any("shell" in col.name.lower() or "01_" in col.name for col in obj.users_collection)
        is_ceiling = "ceiling" in name_lower or "roof" in name_lower
        is_exterior_ground = "ground" in name_lower or "exterior" in name_lower
        if (is_ceiling and in_shell) or is_exterior_ground:
            if not obj.hide_render:
                obj.hide_render = True
                hidden_objects.append(obj)

    overview_path = main_output_path.replace(".png", "_overview.png")
    scene.render.filepath = overview_path

    print(f"Rendering wireframe overview to '{overview_path}'...")
    try:
        bpy.ops.render.render(write_still=True)
        print(f"OVERVIEW_SUCCESS: {overview_path}")
    except Exception as e:
        print(f"Error rendering overview wireframe: {e}")

    # Restore hidden objects
    for obj in hidden_objects:
        obj.hide_render = False

    # Cleanup
    bpy.ops.object.select_all(action='DESELECT')
    temp_cam.select_set(True)
    bpy.ops.object.delete(use_global=False)

    scene.camera = orig_camera
    scene.render.filepath = orig_filepath
    _restore_workbench_shading(scene, backup)

def render_overview_topdown(main_output_path, engine_req=""):
    """Render a straight-down orthographic floor plan view of the scene."""
    import math

    scene = bpy.context.scene
    orig_camera = scene.camera
    orig_filepath = scene.render.filepath

    min_x, min_y, min_z, max_x, max_y, max_z = _compute_scene_bounds()

    center_x = (min_x + max_x) / 2.0
    center_y = (min_y + max_y) / 2.0
    width = max_x - min_x
    height = max_y - min_y

    # Place camera directly above the center, pointing straight down
    # Rotation (0,0,0) with a camera means it looks down -Z in Blender
    bpy.ops.object.camera_add(
        location=(center_x, center_y, max_z + 10.0),
        rotation=(0, 0, 0)
    )
    temp_cam = bpy.context.active_object
    temp_cam.name = "TempTopdownCamera"
    temp_cam.data.type = 'ORTHO'

    # With sensor_fit=AUTO (Blender default), ortho_scale maps to the LARGER
    # render dimension — horizontal for landscape renders. Force VERTICAL so
    # ortho_scale always controls the vertical extent, making the aspect ratio
    # formula below correct: vertical coverage = ortho_scale,
    # horizontal coverage = ortho_scale * (res_x / res_y).
    temp_cam.data.sensor_fit = 'VERTICAL'
    res_x = scene.render.resolution_x or 1920
    res_y = scene.render.resolution_y or 1080
    aspect = res_x / res_y
    scale_for_height = height
    scale_for_width = width / aspect
    temp_cam.data.ortho_scale = max(scale_for_height, scale_for_width) * 1.2

    scene.camera = temp_cam
    backup = _setup_workbench_shading(scene, engine_req=engine_req)

    # Hide ceiling objects for top-down view — they sit directly above and
    # obscure the entire floor plan even with x-ray transparency.
    hidden_objects = []
    for obj in bpy.data.objects:
        if obj.type != 'MESH':
            continue
        name_lower = obj.name.lower()
        in_shell = any("shell" in col.name.lower() or "01_" in col.name for col in obj.users_collection)
        is_ceiling = "ceiling" in name_lower or "roof" in name_lower
        # Also hide ground planes from the Exterior collection
        is_exterior_ground = "ground" in name_lower or "exterior" in name_lower
        if (is_ceiling and in_shell) or is_exterior_ground:
            if not obj.hide_render:
                obj.hide_render = True
                hidden_objects.append(obj)

    topdown_path = main_output_path.replace(".png", "_topdown.png")
    scene.render.filepath = topdown_path

    print(f"Rendering Workbench top-down overview to '{topdown_path}'...")
    try:
        bpy.ops.render.render(write_still=True)
        print(f"TOPDOWN_SUCCESS: {topdown_path}")
    except Exception as e:
        print(f"Error rendering top-down overview: {e}")

    # Restore hidden objects
    for obj in hidden_objects:
        obj.hide_render = False

    # Cleanup
    bpy.ops.object.select_all(action='DESELECT')
    temp_cam.select_set(True)
    bpy.ops.object.delete(use_global=False)

    scene.camera = orig_camera
    scene.render.filepath = orig_filepath
    _restore_workbench_shading(scene, backup)

def render_overview_verify(main_output_path):
    """Render a fixed perspective EEVEE verification camera view of the room (ceiling hidden)."""
    import mathutils
    import math

    scene = bpy.context.scene
    orig_camera = scene.camera
    orig_filepath = scene.render.filepath

    min_x, min_y, min_z, max_x, max_y, max_z = _compute_scene_bounds()

    center_x = (min_x + max_x) / 2.0
    center_y = (min_y + max_y) / 2.0
    width = max_x - min_x
    height = max_y - min_y
    depth = max_z - min_z
    center_z = (min_z + max_z) / 2.0

    diagonal = math.sqrt(width**2 + height**2 + depth**2)
    if diagonal < 5.0:
        diagonal = 10.0

    # Angled offset looking down at center
    cam_x = center_x + diagonal * 0.95
    cam_y = center_y - diagonal * 0.95
    cam_z = center_z + diagonal * 0.85

    bpy.ops.object.camera_add(location=(cam_x, cam_y, cam_z))
    temp_cam = bpy.context.active_object
    temp_cam.name = "TempVerifyCamera"
    temp_cam.data.type = 'PERSP'
    temp_cam.data.lens = 24.0 # wide lens to capture everything

    direction = mathutils.Vector((center_x, center_y, center_z)) - mathutils.Vector((cam_x, cam_y, cam_z))
    rot = direction.to_track_quat('-Z', 'Y')
    temp_cam.rotation_euler = rot.to_euler()

    scene.camera = temp_cam

    verify_path = main_output_path.replace(".png", "_verify.png")
    scene.render.filepath = verify_path

    # Hide ceiling objects so we look directly into the room
    hidden_objects = []
    for obj in bpy.data.objects:
        if obj.type != 'MESH':
            continue
        name_lower = obj.name.lower()
        in_shell = any("shell" in col.name.lower() or "01_" in col.name for col in obj.users_collection)
        is_ceiling = "ceiling" in name_lower or "roof" in name_lower
        if is_ceiling and in_shell:
            if not obj.hide_render:
                obj.hide_render = True
                hidden_objects.append(obj)

    orig_engine = scene.render.engine
    try:
        scene.render.engine = 'BLENDER_EEVEE'
    except Exception:
        try:
            scene.render.engine = 'BLENDER_EEVEE_NEXT'
        except Exception:
            pass

    print(f"Rendering EEVEE perspective verification view to '{verify_path}'...")
    try:
        bpy.ops.render.render(write_still=True)
        print(f"VERIFY_IMAGE_SUCCESS: {verify_path}")
    except Exception as e:
        print(f"Error rendering verification perspective: {e}")

    # Restore hidden objects
    for obj in hidden_objects:
        obj.hide_render = False

    # Cleanup
    bpy.ops.object.select_all(action='DESELECT')
    temp_cam.select_set(True)
    bpy.ops.object.delete(use_global=False)

    scene.camera = orig_camera
    scene.render.filepath = orig_filepath
    scene.render.engine = orig_engine

if __name__ == "__main__":
    main()

