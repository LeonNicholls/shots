Here is a step-by-step user guide detailing the typical production workflow. This sequence is designed to move systematically from structural blocking to final cinematic motion, allowing for targeted corrections along the way to save on computing costs and API usage.

### **Phase 1: Rapid Prototyping**

`npx tsx src/cli.ts generate -i scripts/warehouse.fountain -m scripts/warehouse_metadata.json --mode storyboard --mannequin-edit > log.txt 2>&1`

* **Action:** This initiates the project in storyboard mode.
* **Purpose:** The system bypasses high-fidelity AI image and video generation. It rapidly assembles a video storyboard utilizing static Blender scene renders and text-to-speech dialogue.
* **Benefit:** This allows you to quickly verify 3D staging, spatial blocking, and dialogue timing before committing to heavy rendering times.

---

### **Phase 2: 3D Blocking and Base Rendering**

`npx tsx src/cli.ts generate -i scripts/warehouse.fountain -m scripts/warehouse_metadata.json --mannequin-edit --phases block,render > log.txt 2>&1`

* **Action:** This executes only the `block` and `render` phases of the pipeline.
* **Purpose:** During the `block` phase, the system matches screenplay scenes to 3D archetype templates and standing sets to determine character placements. During the `render` phase, Blender runs in the background to build the scenes and export beauty passes and depth maps for all shots.
* **Benefit:** By isolating these phases, you lock in the geometric foundation and camera angles without spending resources on AI styling just yet.

---

### **Phase 3: Initial AI Image Styling**

`npx tsx src/cli.ts generate -i scripts/warehouse.fountain -m scripts/warehouse_metadata.json --images-only --resolution 1k --mannequin-edit --movie-id 05f6fbde-161f-4eb1-a847-229f5cd15336 --phases style > log.txt 2>&1`

* **Action:** This targets the `style` phase and links to the previously created production using the `--movie-id` flag.
* **Purpose:** The pipeline feeds the Blender beauty renders into the AI image model to generate styled keyframes. The `--mannequin-edit` flag specifically directs the multi-image model to edit the rendered 3D mannequins in place to match your defined character DNA.
* **Benefit:** The `--images-only` flag ensures the pipeline stops before generating video. This gives you the opportunity to review the static keyframes for visual consistency.

---

### **Phase 4: Targeted Keyframe Correction**

`npx tsx src/cli.ts regenerate -i scripts/warehouse.fountain -m scripts/warehouse_metadata.json --images-only --resolution 1k --mannequin-edit --scene 1 --shot 1 --movie-id 05f6fbde-161f-4eb1-a847-229f5cd15336 --phases style > log.txt 2>&1`

* **Action:** This utilizes the `regenerate` command to overwrite the assets for a specific shot (Scene 1, Shot 1).
* **Purpose:** By specifying `--phases style`, the pipeline skips the Blender rendering phase entirely. It reuses the existing viewport renders from your disk and applies a fresh AI image styling pass.
* **Benefit:** This is an efficient way to fix a poorly generated or glitched base frame without having to re-render the 3D scene or restyle the rest of the movie.

---

### **Phase 5: Full Motion and Audio Compilation**

`npx tsx src/cli.ts generate -i scripts/warehouse.fountain -m scripts/warehouse_metadata.json --resolution 1K --video-model veo-3.1-lite --video-resolution 720p --mannequin-edit --movie-id 05f6fbde-161f-4eb1-a847-229f5cd15336 --phases motion > log.txt 2>&1`

* **Action:** This command advances the project to the final `motion` phase.
* **Purpose:** It automatically loads the finalized styled images from disk and feeds them to the chosen video model (`veo-3.1-lite`). The Veo model generates both the video and native audio to compile the final movie.

---

### **Phase 6: Targeted Motion Correction**

`npx tsx src/cli.ts regenerate -i scripts/warehouse.fountain -m scripts/warehouse_metadata.json --resolution 1K --video-model veo-3.1-lite --video-resolution 720p --mannequin-edit --scene 1 --shot 10 --movie-id 05f6fbde-161f-4eb1-a847-229f5cd15336 --phases motion --skip-ambient`

* **Action:** This regenerates the video output for a single problematic shot (Scene 1, Shot 10).
* **Purpose:** It re-runs the AI video generation exclusively for the designated shot using the existing styled keyframe. The `--skip-ambient` flag skips the MMAudio environmental ambiance generation pass for this shot.
* **Benefit:** Saves significant time and API costs when iterating on specific moments of complex motion, while still retaining the core text-to-speech dialogue.