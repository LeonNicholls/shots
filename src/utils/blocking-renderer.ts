import { createCanvas, Canvas, CanvasRenderingContext2D } from 'canvas';
import { MovieShot, MovieSequence } from '../schemas/movie-document';
import { z } from 'zod';

/** Inline blocking data type matching the render method's expected shape */
type BlockingData = {
  actors?: Array<{ id: string; position: number[]; orientation: number }>;
  props?: Array<{ id: string; position: number[]; dimensions?: number[] }>;
  camera?: { position: number[]; yaw: number; fov: number };
  establishing_camera?: { position: number[]; yaw: number; fov: number };
};

/**
 * Utility class for rendering minimalist technical blocking diagrams.
 * Uses a Cartesian coordinate system: 0,0 is center, X increases RIGHT, Y increases UP.
 */
export class BlockingRenderer {
  private readonly WIDTH = 1280;
  private readonly HEIGHT = 720;

  private readonly COLORS = {
    bg: '#BFE0F6',
    grid: '#A2CBE8',
    darkBlue: '#16528E',
    white: '#FFFFFF',
    black: '#000000',
    textDark: '#1A3A5A',
    cameraAccent: '#D35400',
    propFill: 'rgba(162, 203, 232, 0.7)'
  };

  /**
   * Renders a blocking diagram to a Buffer.
   * @param data The spatial blocking data.
   * @param shot Optional shot object for header info.
   * @param scene Optional scene object for header info.
   * @param movieTitle Optional movie title for header info.
   * @returns A Buffer containing the rendered JPEG image.
   */
  async render(data: BlockingData, shot?: MovieShot, scene?: any, movieTitle?: string): Promise<Buffer> {
    const canvas = createCanvas(this.WIDTH, this.HEIGHT);
    const ctx = canvas.getContext('2d');

    // --- 1. Layout Calculations ---
    const sidebarWidth = 280;
    const mainAreaWidth = this.WIDTH - sidebarWidth - 60; // 20px margins
    const mainAreaHeight = this.HEIGHT - 140 - 20; // 120px header + margins

    // --- 2. Dynamic Bounding Box & Auto-Scaling ---
    let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
    
    const trackPoint = (pos: number[]) => {
        if (!pos || pos.length < 2) return;
        minX = Math.min(minX, pos[0]); maxX = Math.max(maxX, pos[0]);
        minY = Math.min(minY, pos[1]); maxY = Math.max(maxY, pos[1]);
    };

    if (data.actors) data.actors.forEach(a => { if (a.position) trackPoint(a.position); });
    if (data.props) data.props.forEach(p => { if (p.position) trackPoint(p.position); });
    const activeCamera = data.camera || data.establishing_camera;
    if (activeCamera && activeCamera.position) trackPoint(activeCamera.position);

    if (minX === Infinity) { minX = -5; maxX = 5; minY = -5; maxY = 5; }

    const pad = 2.0; 
    minX -= pad; maxX += pad; minY -= pad; maxY += pad;

    const sceneW = maxX - minX;
    const sceneH = maxY - minY;

    const SCALE = Math.min(mainAreaWidth / sceneW, mainAreaHeight / sceneH);
    
    const bboxCenterX = (minX + maxX) / 2;
    const bboxCenterY = (minY + maxY) / 2;
    const visualCenterX = (mainAreaWidth / 2) + 20;
    const visualCenterY = (this.HEIGHT / 2) + 40;

    const toCanvas = (x: number, y: number) => {
        return {
            cx: visualCenterX + (x - bboxCenterX) * SCALE,
            cy: visualCenterY - (y - bboxCenterY) * SCALE 
        };
    };

    // --- 3. Draw Background & Layout Boxes ---
    ctx.fillStyle = this.COLORS.bg;
    ctx.fillRect(0, 0, this.WIDTH, this.HEIGHT);

    // Main Diagram Box
    ctx.fillStyle = this.COLORS.white;
    ctx.fillRect(20, 120, mainAreaWidth + 20, this.HEIGHT - 140);
    ctx.strokeStyle = this.COLORS.darkBlue;
    ctx.lineWidth = 2;
    ctx.strokeRect(20, 120, mainAreaWidth + 20, this.HEIGHT - 140);

    // Sidebar Box
    ctx.fillStyle = this.COLORS.white;
    ctx.fillRect(this.WIDTH - sidebarWidth - 20, 120, sidebarWidth, this.HEIGHT - 140);
    ctx.strokeRect(this.WIDTH - sidebarWidth - 20, 120, sidebarWidth, this.HEIGHT - 140);

    // --- 4. Draw Grid ---
    const origin = toCanvas(0, 0);
    ctx.strokeStyle = this.COLORS.grid;
    ctx.lineWidth = 1;
    
    const startX = origin.cx % SCALE;
    for (let x = startX; x <= mainAreaWidth + 20; x += SCALE) {
        if (x > 20) { ctx.beginPath(); ctx.moveTo(x, 120); ctx.lineTo(x, this.HEIGHT - 20); ctx.stroke(); }
    }
    
    const startY = origin.cy % SCALE;
    for (let y = startY; y <= this.HEIGHT - 20; y += SCALE) {
        if (y > 120) { ctx.beginPath(); ctx.moveTo(20, y); ctx.lineTo(mainAreaWidth + 40, y); ctx.stroke(); }
    }

    // --- 5. Draw Props ---
    if (data.props) {
        data.props.forEach((prop, index) => {
            const { cx, cy } = toCanvas(prop.position[0], prop.position[1]);
            ctx.fillStyle = this.COLORS.propFill;
            ctx.strokeStyle = this.COLORS.darkBlue;
            ctx.lineWidth = 2;

            if (prop.id.toUpperCase().includes('TABLE')) {
                const dims = prop.dimensions || [1.2, 1.2];
                const w = dims[0] * SCALE;
                const h = dims[1] * SCALE;
                ctx.fillRect(cx - w/2, cy - h/2, w, h);
                ctx.strokeRect(cx - w/2, cy - h/2, w, h);
                // Large props get text directly
                this.drawText(ctx, prop.id.toUpperCase(), cx, cy, 11, 'center', this.COLORS.darkBlue, true, true);
            } else {
                ctx.beginPath();
                ctx.arc(cx, cy, 12, 0, Math.PI * 2);
                ctx.fill();
                ctx.stroke();
                
                // Draw Number Index inside prop circle
                this.drawText(ctx, (index + 1).toString(), cx, cy + 4, 11, 'center', this.COLORS.darkBlue, true, false);
            }
        });
    }

    // --- 6. Draw Actors ---
    if (data.actors) {
        data.actors.forEach(actor => {
            if (!actor.position) return;
            const { cx, cy } = toCanvas(actor.position[0], actor.position[1]);
            
            ctx.save();
            ctx.translate(cx, cy);
            
            const rotRad = (actor.orientation - 90) * Math.PI / 180;
            ctx.rotate(rotRad);

            ctx.fillStyle = this.COLORS.darkBlue;
            ctx.beginPath();
            ctx.ellipse(0, 0, 20, 30, 0, 0, Math.PI * 2);
            ctx.fill();

            ctx.fillStyle = this.COLORS.bg;
            ctx.beginPath();
            ctx.arc(0, 0, 12, 0, Math.PI * 2);
            ctx.fill();
            ctx.strokeStyle = this.COLORS.darkBlue;
            ctx.stroke();

            ctx.fillStyle = this.COLORS.darkBlue;
            ctx.beginPath();
            ctx.moveTo(35, 0); ctx.lineTo(25, -10); ctx.lineTo(25, 10);
            ctx.fill();

            ctx.restore();

            // Label
            this.drawText(ctx, `'${actor.id.toUpperCase()}'`, cx, cy - 45, 14, 'center', this.COLORS.black, true, true);
        });
    }

    // --- 7. Draw Camera ---
    const cam = data.camera || data.establishing_camera;
    if (cam) {
        const { cx, cy } = toCanvas(cam.position[0], cam.position[1]);
        
        ctx.save();
        ctx.translate(cx, cy);
        
        const finalYawRad = (cam.yaw - 90) * Math.PI / 180;
        ctx.rotate(finalYawRad);

        ctx.strokeStyle = this.COLORS.cameraAccent;
        ctx.lineWidth = 1.5; 
        ctx.setLineDash([5, 5]);
        const fovRad = (cam.fov) * Math.PI / 180;
        const sightDistance = SCALE * 4;

        ctx.beginPath();
        ctx.moveTo(0, 0);
        ctx.lineTo(Math.cos(fovRad/2) * sightDistance, Math.sin(fovRad/2) * sightDistance);
        ctx.stroke();

        ctx.beginPath();
        ctx.moveTo(0, 0);
        ctx.lineTo(Math.cos(-fovRad/2) * sightDistance, Math.sin(-fovRad/2) * sightDistance);
        ctx.stroke();
        
        ctx.beginPath();
        ctx.arc(0, 0, sightDistance * 0.8, -fovRad/2, fovRad/2);
        ctx.stroke();
        
        ctx.setLineDash([]); 

        ctx.fillStyle = this.COLORS.cameraAccent;
        ctx.fillRect(-15, -10, 30, 20);
        
        ctx.beginPath();
        ctx.moveTo(15, -10); ctx.lineTo(30, -15); ctx.lineTo(30, 15); ctx.lineTo(15, 10);
        ctx.fill();

        ctx.beginPath(); ctx.arc(-5, -15, 8, 0, Math.PI * 2); ctx.fill();
        ctx.beginPath(); ctx.arc(10, -15, 8, 0, Math.PI * 2); ctx.fill();

        ctx.restore();
        const camLabel = data.establishing_camera && !data.camera ? 'EST' : 'C1';
        this.drawText(ctx, camLabel, cx, cy + 30, 12, 'center', this.COLORS.cameraAccent, true, true);
    }

    // --- 8. Draw Top Header UI ---
    ctx.fillStyle = this.COLORS.white;
    ctx.fillRect(20, 20, this.WIDTH - 40, 80);
    ctx.strokeStyle = this.COLORS.darkBlue;
    ctx.lineWidth = 2;
    ctx.strokeRect(20, 20, this.WIDTH - 40, 80);
    
    ctx.beginPath(); ctx.moveTo(20, 45); ctx.lineTo(this.WIDTH - 20, 45); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(20, 70); ctx.lineTo(this.WIDTH - 20, 70); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(this.WIDTH / 2, 20); ctx.lineTo(this.WIDTH / 2, 45); ctx.stroke();

    this.drawText(ctx, `MOVIE: ${movieTitle || 'Untitled'}`, 30, 38, 14, 'left', this.COLORS.black, true);
    
    if (shot?.camera) {
        const camDetails = `CAMERA: C1 - ${shot.camera.shot_type} (${shot.camera.camera_movement}, ${shot.camera.focal_length_mm}mm, ${shot.camera.aperture}, Yaw: ${shot.camera.yaw_angle_degrees}°)`;
        this.drawText(ctx, camDetails, this.WIDTH / 2 + 10, 38, 14, 'left', this.COLORS.black, true);
    }
    
    if (scene) {
        const sceneLabel = `SCENE ${scene.scene_id?.split('_')[1] || '?'}: ${scene.situational_setup?.split('.')[0] || ''}`;
        this.drawText(ctx, sceneLabel, 30, 63, 14, 'left', this.COLORS.black, true);
    }

    if (shot) {
        const shotLabel = `SHOT ${shot.shot_id?.split('_')[1] || '?'}: ${shot.camera?.shot_type || ''} (${shot.visual_details?.split('.')[0] || ''})`;
        this.drawText(ctx, shotLabel, 30, 88, 14, 'left', this.COLORS.black, true);
    }

    // --- 9. Draw Sidebar Legend ---
    const sidebarX = this.WIDTH - sidebarWidth - 10;
    let sidebarY = 150;

    this.drawText(ctx, "LEGEND", sidebarX + 10, sidebarY, 16, 'left', this.COLORS.darkBlue, true);
    sidebarY += 30;

    // Actors section
    if (data.actors && data.actors.length > 0) {
        this.drawText(ctx, "ACTORS:", sidebarX + 10, sidebarY, 12, 'left', this.COLORS.textDark, true);
        sidebarY += 20;
        data.actors.forEach(actor => {
            this.drawText(ctx, `● ${actor.id.toUpperCase()}`, sidebarX + 20, sidebarY, 12, 'left', this.COLORS.black);
            sidebarY += 18;
        });
        sidebarY += 15;
    }

    // Props section
    if (data.props && data.props.length > 0) {
        this.drawText(ctx, "PROPS:", sidebarX + 10, sidebarY, 12, 'left', this.COLORS.textDark, true);
        sidebarY += 20;
        data.props.forEach((prop, index) => {
            const label = prop.id.toUpperCase().includes('TABLE') ? `■ ${prop.id.toUpperCase()}` : `[${index + 1}] ${prop.id.toUpperCase()}`;
            this.drawText(ctx, label, sidebarX + 20, sidebarY, 12, 'left', this.COLORS.black);
            sidebarY += 18;
        });
    }

    return canvas.toBuffer('image/jpeg', { quality: 0.95 });
  }

  private drawText(ctx: CanvasRenderingContext2D, text: string, x: number, y: number, size = 12, align: CanvasTextAlign = 'center', color = this.COLORS.textDark, bold = false, halo = false) {
    ctx.font = `${bold ? 'bold ' : ''}${size}px Arial`;
    ctx.textAlign = align;
    
    if (halo) {
        ctx.lineWidth = 6;
        ctx.strokeStyle = '#FFFFFF';
        ctx.lineJoin = 'round';
        ctx.strokeText(text, x, y);
    }
    
    ctx.fillStyle = color;
    ctx.fillText(text, x, y);
  }
}
