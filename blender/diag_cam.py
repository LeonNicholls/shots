"""Check all CAM_master objects in shot_001.blend to see which one is local."""
import bpy

shot_blend = "output/da9f267e-e68c-4eb3-9bcf-5210a9bab20d/blocking_3d/scene_01/shot_files/shot_001.blend"
bpy.ops.wm.open_mainfile(filepath=shot_blend)

print("\n=== ALL CAMERA OBJECTS ===")
for o in bpy.data.objects:
    if o.type == 'CAMERA' or (o.type == 'EMPTY' and ('_FP' in o.name or '_FT' in o.name)):
        lib = o.library.name if o.library else "LOCAL"
        wl = o.matrix_world.translation
        rot = o.rotation_euler
        print(f"  {o.name:30s} | {lib:20s} | loc=({wl.x:.3f}, {wl.y:.3f}, {wl.z:.3f}) | rot=({rot.x:.4f}, {rot.y:.4f}, {rot.z:.4f})")

# Check scene camera
sc = bpy.context.scene.camera
if sc:
    lib = sc.library.name if sc.library else "LOCAL"
    print(f"\nScene active camera: {sc.name} ({lib})")

print("\n=== DONE ===")
