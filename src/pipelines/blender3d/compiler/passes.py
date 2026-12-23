import bpy
import os

def setup_render_settings(spec):
    scene = bpy.context.scene
    scene.render.engine = 'BLENDER_EEVEE'
    
    # Standard settings
    render_config = spec.get('render_config', {})
    res = render_config.get('resolution', [1920, 1080])
    scene.render.resolution_x = res[0]
    scene.render.resolution_y = res[1]
    
    scene.render.image_settings.file_format = 'PNG'

def render_shot(shot_id, out_dir, camera_name=None):
    scene = bpy.context.scene
    cam_name = camera_name or f"cam_{shot_id}"
    camera = bpy.data.objects.get(cam_name)
    if not camera:
        print(f"  ❌ Camera {cam_name} not found!")
        return
    
    scene.camera = camera
    shot_dir = os.path.join(out_dir, "shots", shot_id)
    os.makedirs(shot_dir, exist_ok=True)
    
    # 1. Render Beauty Pass
    scene.view_layers[0].material_override = None
    scene.render.image_settings.color_mode = 'RGB'
    scene.render.image_settings.color_depth = '8'
    scene.render.filepath = os.path.join(shot_dir, "beauty.png")
    bpy.ops.render.render(write_still=True)
    
    # 2. Render Depth Pass (using Material Override)
    depth_mat = get_or_create_depth_material()
    scene.view_layers[0].material_override = depth_mat
    scene.render.image_settings.color_mode = 'BW'
    scene.render.image_settings.color_depth = '16'
    scene.render.filepath = os.path.join(shot_dir, "depth.png")
    bpy.ops.render.render(write_still=True)
    
    # Cleanup
    scene.view_layers[0].material_override = None
    
    print(f"  ✅ Rendered {shot_id} (Beauty + Depth) using {cam_name}")
    
    # 3. Masks (Stub)
    setup_mask_passes(shot_dir)

def get_or_create_depth_material():
    mat_name = "CineNodeDepthMaterial"
    if mat_name in bpy.data.materials:
        return bpy.data.materials[mat_name]
        
    mat = bpy.data.materials.new(mat_name)
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    nodes.clear()
    
    output = nodes.new('ShaderNodeOutputMaterial')
    emit = nodes.new('ShaderNodeEmission')
    cam_data = nodes.new('ShaderNodeCameraData')
    
    # Map range to normalize depth (0-10 meters -> 0-1)
    # Most indoor scenes are within 10m
    map_range = nodes.new('ShaderNodeMapRange')
    map_range.inputs[1].default_value = 0.1 # From min (clip start)
    map_range.inputs[2].default_value = 10.0 # To max (10m)
    map_range.inputs[3].default_value = 1.0 # Result min (Near = White)
    map_range.inputs[4].default_value = 0.0 # Result max (Far = Black)
    
    mat.node_tree.links.new(cam_data.outputs['View Distance'], map_range.inputs[0])
    mat.node_tree.links.new(map_range.outputs[0], emit.inputs[0])
    mat.node_tree.links.new(emit.outputs[0], output.inputs[0])
    
    return mat

def setup_mask_passes(shot_dir):
    os.makedirs(os.path.join(shot_dir, "masks"), exist_ok=True)
