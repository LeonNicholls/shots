import bpy
import math
from scene_lib import (
    reset_scene, setup_world, mat, textured_mat, unwrap_mesh,
    cube, cylinder, camera, import_glb_asset, add_light, add_empty,
    setup_collections, configure_eevee_renderer
)

# --- 1. SET CONSTANTS & CONFIGURATIONS ---
ROOM_W = 6.0   # Width (X)
ROOM_L = 8.0   # Length (Y)
ROOM_H = 3.2   # Height (Z)

# Offsets for Wall Placements (Wall center coordinates)
WALL_N_Y = ROOM_L / 2
WALL_S_Y = -ROOM_L / 2
WALL_E_X = ROOM_W / 2
WALL_W_X = -ROOM_W / 2

# Colors representing the dystopian executive office
COLOR_CONCRETE = (0.15, 0.15, 0.15, 1.0)
COLOR_PANEL_BLACK = (0.05, 0.05, 0.05, 1.0)
COLOR_COPPER_VEIN = (0.8, 0.35, 0.15, 1.0)
COLOR_METAL_DARK = (0.08, 0.08, 0.09, 1.0)
COLOR_GLASS_TINT = (0.05, 0.1, 0.1, 0.8)
COLOR_DIGI_CYAN = (0.0, 0.8, 1.0, 1.0)
COLOR_DIGI_MAGENTA = (1.0, 0.0, 0.4, 1.0)
COLOR_DIGI_GREEN = (0.0, 1.0, 0.2, 1.0)
COLOR_AMBER = (1.0, 0.5, 0.0, 1.0)

# --- 2. SMOOTH SHADING HELPERS ---
def smooth(obj, angle_deg=35):
    me = obj.data
    for p in me.polygons:
        p.use_smooth = True
    try:
        me.use_auto_smooth = True
        me.auto_smooth_angle = math.radians(angle_deg)
    except AttributeError:
        # Blender 4.1+ fallback: use smooth by angle modifier
        mod = obj.modifiers.new("SmoothByAngle", 'SMOOTH_BY_ANGLE') if hasattr(bpy.types, 'SmoothByAngleModifier') else None
    return obj

# --- 3. CUSTOM GEOMETRY BLUEPRINTS ---
def build_custom_desk(name, location, coll):
    """Builds the custom-built, cantilevered anodized aluminum and glass desk."""
    x, y, z = location
    parent_empty = add_empty(name, location, coll, name, 0.0, False, 1.5, '["table"]')
    
    m_metal = mat("Desk_Metal", COLOR_METAL_DARK, rough=0.2, metal=0.95)
    m_glass = mat("Desk_Glass", COLOR_GLASS_TINT, rough=0.1, metal=0.1)
    m_glow = mat("Desk_Holo_Glow", COLOR_DIGI_CYAN, emit=2.0)
    
    # Cantilevered base (West side heavy support leg)
    leg = cube("Desk_Support_Leg", (-0.9, 0, 0.35), (0.2, 0.8, 0.7), m_metal, coll=coll)
    leg.parent = parent_empty
    
    # Cantilever arm/structure spanning East
    arm = cube("Desk_Cantilever_Arm", (0, 0, 0.65), (1.6, 0.7, 0.1), m_metal, coll=coll)
    arm.parent = parent_empty
    
    # Glass desk top surface (at Z = 0.72)
    top_surf = cube("Desk_Top_Glass", (0, 0, 0.71), (2.0, 0.9, 0.04), m_glass, coll=coll)
    top_surf.parent = parent_empty
    
    # Holographic projection emitter plate built key center-right
    emitter = cube("Desk_Holo_Plate", (0.3, 0.05, 0.715), (0.4, 0.3, 0.01), m_glow, coll=coll)
    emitter.parent = parent_empty
    
    # Warm amber LED lighting under the desk lips (directed light downwards)
    add_light("Desk_Under_Light", 'POINT', (0.0, 0.0, 0.55), color=COLOR_AMBER, power=80.0, coll=coll)
    under_light = bpy.context.active_object
    under_light.parent = parent_empty
    
    return parent_empty

def build_server_stack(name, location, coll):
    """Builds a tall floor-to-ceiling 19-inch rack with glowing modular segments."""
    x, y, z = location
    parent_empty = add_empty(name, location, coll, name, 0.0, False, 1.0, '["rack"]')
    
    m_rack = mat("Server_Rack_Frame", (0.05, 0.05, 0.05, 1.0), rough=0.4, metal=0.8)
    m_nodes = mat("Server_Node", (0.1, 0.1, 0.12, 1.0), rough=0.3, metal=0.7)
    m_glow_g = mat("LED_Green", COLOR_DIGI_GREEN, emit=3.0)
    m_glow_m = mat("LED_Magenta", COLOR_DIGI_MAGENTA, emit=3.0)
    
    # Main outer cabinet enclosure
    cab = cube("Server_Cabinet", (0, 0, ROOM_H/2), (0.8, 0.6, ROOM_H), m_rack, coll=coll)
    cab.parent = parent_empty
    
    # Modules running from floor to ceiling
    num_units = 14
    unit_h = (ROOM_H - 0.3) / num_units
    for i in range(num_units):
        z_pos = 0.15 + i * unit_h + unit_h/2
        # Module block
        mod = cube(f"Server_Node_{i}", (0.02, -0.01, z_pos), (0.7, 0.54, unit_h - 0.02), m_nodes, coll=coll)
        mod.parent = parent_empty
        
        # Add tiny diagnostic LEDs (Magenta and Green alternating pattern)
        led_col = m_glow_g if i % 2 == 0 else m_glow_m
        led1 = cube(f"Server_LED_A_{i}", (-0.25, -0.285, z_pos + 0.02), (0.02, 0.01, 0.02), led_col, coll=coll)
        led1.parent = parent_empty
        led2 = cube(f"Server_LED_B_{i}", (-0.21, -0.285, z_pos - 0.02), (0.02, 0.01, 0.02), led_col, coll=coll)
        led2.parent = parent_empty
        
    return parent_empty

def build_steel_credenza(name, location, coll):
    """Builds a low-profile storage credenza with industrial heavy latches."""
    parent_empty = add_empty(name, location, coll, name, 0.0, False, 1.2, '["credenza"]')
    
    m_steel = mat("Steel_Credenza", (0.4, 0.4, 0.42, 1.0), rough=0.15, metal=0.95)
    m_latches = mat("Credenza_Latches", (0.05, 0.05, 0.05, 1.0), rough=0.5, metal=0.9)
    
    # Low profile storage body (length 2.2m along X, depth 0.55m along Y, height 0.75m Z)
    body = cube("Credenza_Body", (0, 0, 0.375), (2.2, 0.55, 0.75), m_steel, coll=coll)
    body.parent = parent_empty
    
    # Heavy door dividers & industrial latch details
    for dx in [-0.7, 0.0, 0.7]:
        latch = cube(f"Credenza_Latch_{dx}", (dx, -0.28, 0.45), (0.08, 0.04, 0.15), m_latches, coll=coll)
        latch.parent = parent_empty
        
    return parent_empty

# --- 4. SCENE CONSTRUCTION & SHELL ---
def build_shell(cols):
    m_floor = mat("Floor_Obsidian", (0.02, 0.02, 0.025, 1.0), rough=0.18, metal=0.4)
    m_ceiling = mat("Plenum_Ceiling", (0.01, 0.01, 0.01, 1.0), rough=0.8, metal=0.1)
    m_concrete = mat("Concrete_Shuttered", (0.18, 0.18, 0.18, 1.0), rough=0.7)
    m_acoustic = mat("Acoustic_Panels", COLOR_PANEL_BLACK, rough=0.9)
    m_bronze = mat("Bronze_Frame", (0.3, 0.22, 0.15, 1.0), rough=0.3, metal=0.8)
    m_glass = mat("Rain_Glass", (0.8, 0.85, 0.9, 0.1), rough=0.1, metal=0.0) # Transparent-ish
    
    # Floor (Sitting Z at -0.05 so floor level is Z=0)
    f_thick = 0.1
    floor = cube("Floor", (0, 0, -f_thick/2), (ROOM_W, ROOM_L, f_thick), m_floor, coll=cols["01_Shell"])
    
    # Ceiling
    ceil = cube("Ceiling", (0, 0, ROOM_H + f_thick/2), (ROOM_W, ROOM_L, f_thick), m_ceiling, coll=cols["01_Shell"])
    
    # NORTH WALL WITH MAIN WINDOW OPENING
    # Let's frame the floor-to-ceiling panoramic window on the far wall (+Y)
    w_thickness = 0.25
    # Window segments: Outer side framings flanking the panoramic window (window width 4.8m centered)
    cube("Wall_North_Left", (-2.7, WALL_N_Y + w_thickness/2, ROOM_H/2), (0.6, w_thickness, ROOM_H), m_concrete, coll=cols["01_Shell"])
    cube("Wall_North_Right", (2.7, WALL_N_Y + w_thickness/2, ROOM_H/2), (0.6, w_thickness, ROOM_H), m_concrete, coll=cols["01_Shell"])
    
    # Bronze window framing & Glass pane at (+Y)
    cube("Window_Frame_N_Lower", (0, WALL_N_Y, 0.05), (5.4, 0.12, 0.1), m_bronze, coll=cols["02_Architecture"])
    cube("Window_Frame_N_Upper", (0, WALL_N_Y, ROOM_H - 0.05), (5.4, 0.12, 0.1), m_bronze, coll=cols["02_Architecture"])
    cube("Window_Frame_N_Left", (-2.4, WALL_N_Y, ROOM_H/2), (0.1, 0.12, ROOM_H), m_bronze, coll=cols["02_Architecture"])
    cube("Window_Frame_N_Right", (2.4, WALL_N_Y, ROOM_H/2), (0.1, 0.12, ROOM_H), m_bronze, coll=cols["02_Architecture"])
    
    # Large monolithic glass pane
    pane = cube("Panoramic_Glass", (0, WALL_N_Y, ROOM_H/2), (4.7, 0.02, ROOM_H - 0.1), m_glass, coll=cols["02_Architecture"])
    
    # EAST & WEST WALLS with Acoustic Panels
    # East Wall
    cube("Wall_East_Base", (WALL_E_X + w_thickness/2, 0, ROOM_H/2), (w_thickness, ROOM_L, ROOM_H), m_concrete, coll=cols["01_Shell"])
    # Inner acoustic geometric panels
    for py in [-2.5, 0.0, 2.5]:
        panel = cube(f"Acoustic_Panel_E_{py}", (WALL_E_X - 0.04, py, ROOM_H/2), (0.08, 1.8, ROOM_H - 0.6), m_acoustic, coll=cols["01_Shell"])
        
    # West Wall
    cube("Wall_West_Base", (WALL_W_X - w_thickness/2, 0, ROOM_H/2), (w_thickness, ROOM_L, ROOM_H), m_concrete, coll=cols["01_Shell"])
    for py in [-2.5, 0.0, 2.5]:
        panel = cube(f"Acoustic_Panel_W_{py}", (WALL_W_X + 0.04, py, ROOM_H/2), (0.08, 1.8, ROOM_H - 0.6), m_acoustic, coll=cols["01_Shell"])

    # SOUTH WALL featuring a Doorway/Entrance Opening (Clear unobstructed circulation)
    # Doorway at X=-1.0 (from X=-1.5 to X=-0.5), width 1.0m, height 2.4m
    # Left flanking wall segment
    cube("Wall_South_Left", (-2.25, WALL_S_Y - w_thickness/2, ROOM_H/2), (1.5, w_thickness, ROOM_H), m_concrete, coll=cols["01_Shell"])
    # Middle flanking wall segment between doorway and East corner
    cube("Wall_South_Right", (1.75, WALL_S_Y - w_thickness/2, ROOM_H/2), (2.5, w_thickness, ROOM_H), m_concrete, coll=cols["01_Shell"])
    # Lintel structure above the 2.4m tall doorway
    cube("Wall_South_Lintel", (-1.0, WALL_S_Y - w_thickness/2, (ROOM_H + 2.4)/2), (1.0, w_thickness, ROOM_H - 2.4), m_concrete, coll=cols["01_Shell"])

    # EXPOSED METAL COLUMNS (Heavy heavy structure)
    m_iron = mat("Exposed_Iron", (0.1, 0.1, 0.11, 1.0), rough=0.35, metal=0.9)
    for col_y in [-3.0, 3.0]:
        col_w = cylinder(f"Pillar_West_{col_y}", (WALL_W_X + 0.22, col_y, ROOM_H/2), 0.12, ROOM_H, m_iron, coll=cols["02_Architecture"])
        col_e = cylinder(f"Pillar_East_{col_y}", (WALL_E_X - 0.22, col_y, ROOM_H/2), 0.12, ROOM_H, m_iron, coll=cols["02_Architecture"])


def build_anchors(coll):
    # Desk standing/seated spot (facing South at the main entrance side)
    add_empty(
        name="anchor_executive_chair",
        location=(0.0, 1.5, 0.0),
        coll=coll,
        snap_name="anchor_executive_chair",
        facing_deg=180.0,
        is_action_zone=True,
        footprint_radius=0.75,
        archetype_tags='["seated_actor"]'
    )
    
    # Guest sitting spot/standing desk meeting spot facing Desk (facing North)
    add_empty(
        name="anchor_guest_front",
        location=(0.0, -0.5, 0.0),
        coll=coll,
        snap_name="anchor_guest_front",
        facing_deg=0.0,
        is_action_zone=True,
        footprint_radius=0.8,
        archetype_tags='["standing_actor", "seated_actor"]'
    )

    # Lounge area corner anchor near southeast corner (sitting in Barca)
    add_empty(
        name="anchor_lounge_barca",
        location=(1.8, -2.6, 0.0),
        coll=coll,
        snap_name="anchor_lounge_barca",
        facing_deg=315.0,
        is_action_zone=True,
        footprint_radius=0.75,
        archetype_tags='["seated_actor"]'
    )


# --- 5. MAIN MAIN MODULE ---
def main():
    reset_scene()
    
    # Start with a bright cool ambient blue/magenta world fill consistent with rain street backlighting
    setup_world(color=(0.35, 0.45, 0.65, 1.0), strength=0.7)
    
    cols = setup_collections()
    
    # Build core shells and architectural blocks
    build_shell(cols)
    
    # Establish custom industrial furniture
    # Custom Cantilevered executive desk in North-Central zone
    build_custom_desk("Custom_Cantilever_Desk", (0.0, 1.5, 0.0), cols["04_Furniture"])
    
    # Low-profile Brushed Steel Storage cabinet at far South wall (centered on East section)
    build_steel_credenza("Brushed_Steel_Credenza", (1.7, -3.4, 0.0), cols["04_Furniture"])
    
    # Floor-to-ceiling server rack column integrated into West partition wall (at Y=0)
    build_server_stack("Server_Stack_Tower", (WALL_W_X + 0.35, 0.0, 0.0), cols["04_Furniture"])
    
    # --- IMPORT LIBRARY GEOMETRY ASSETS ---
    # Executive Ergonomic Seat at desk coordinates, rotated 180 degrees to face South (-Y)
    # Native Import Office Chair
    import_glb_asset(
        filename="office_chair.glb",
        name="Executive_Task_Chair",
        location=[0.0, 0.7, 0.0],
        rotation_z=180.0,
        scale=1.0,
        collection_name="04_Furniture"
    )
    
    # Worn Lounge Chair in the Corner (Southeast corner, rotated 315 to face North-West inside the room)
    # Using 'leather_armchair.glb' scaled to correct human comfort proportions.
    import_glb_asset(
        filename="leather_armchair.glb",
        name="Worn_Lounge_Armchair",
        location=[1.8, -2.6, 0.0],
        rotation_z=315.0,
        scale=0.45,
        collection_name="04_Furniture"
    )
    
    # --- 6. ADD DYNAMIC LIGHT SOURCES ---
    # Strong Cold Volumetric Window Ambient Light filtering inside (acting as huge billboard glare)
    add_light("Billboard_Window_Backlight", 'AREA', (0.0, WALL_N_Y + 0.1, ROOM_H/2), color=COLOR_DIGI_CYAN, power=800.0, coll=cols["03_Lighting"])
    billboard_light = bpy.context.active_object
    billboard_light.rotation_euler = (math.radians(90), 0.0, 0.0)
    
    # Neon Magenta strip glow over the geometric joints (Ceiling ambient accent)
    add_light("Ceiling_Accent_Magenta", 'POINT', (0.0, 0.0, ROOM_H - 0.2), color=COLOR_DIGI_MAGENTA, power=300.0, coll=cols["03_Lighting"])

    # Create dynamic shadow-casting spotlights overhead centered
    add_light("Overhead_Spot_Desk", 'SPOT', (0.0, 1.5, ROOM_H - 0.3), color=(0.85, 0.9, 1.0, 1.0), power=500.0, coll=cols["03_Lighting"])
    spot = bpy.context.active_object
    spot.data.spot_size = math.radians(65)
    spot.data.spot_blend = 0.25

    # Register snap anchors
    build_anchors(cols["06_Markers"])
    
    # STAGE SEVERAL WEARABLE CAMERAS (Master Wide & Diagonal Shots Inside the space)
    # CAM_master_wide: Positioned inside room by South wall, looking North at panoramic window
    cam1 = camera("CAM_master_wide", (0.0, -ROOM_L/2 + 0.8, 1.65), (0.0, 1.5, 1.1), focal_length=24.0, coll=cols["05_Camera"])
    # CAM_diagonal: Angle shot from Southwest looking Northeast at server stack & main desk
    cam2 = camera("CAM_diagonal", (-2.2, -ROOM_L/2 + 1.2, 1.8), (0.2, 1.2, 1.0), focal_length=28.0, coll=cols["05_Camera"])
    
    # Assign active camera for initialization rendering to CAM_master_wide
    bpy.context.scene.camera = cam1
    
    # Configure production/viewport renderer
    configure_eevee_renderer()

if __name__ == "__main__":
    main()
