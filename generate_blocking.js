// https://gemini.google.com/app/eced333b6c008d36
const { createCanvas } = require('canvas');
const fs = require('fs');

const rawData = fs.readFileSync('movie_sequence.json');
const movieData = JSON.parse(rawData);

const WIDTH = 1280;
const HEIGHT = 720;

const COLORS = {
    bg: '#BFE0F6',
    grid: '#A2CBE8',
    darkBlue: '#16528E',
    white: '#FFFFFF',
    black: '#000000',
    textDark: '#1A3A5A',
    cameraAccent: '#D35400' 
};

// drawText includes an optional "halo" effect to cut through overlapping shapes
function drawText(ctx, text, x, y, size = 12, align = 'center', color = COLORS.textDark, bold = false, halo = false) {
    ctx.font = `${bold ? 'bold ' : ''}${size}px Arial`;
    ctx.textAlign = align;
    
    if (halo) {
        ctx.lineWidth = 4;
        ctx.strokeStyle = 'rgba(255, 255, 255, 0.85)';
        ctx.lineJoin = 'round';
        ctx.strokeText(text, x, y);
    }
    
    ctx.fillStyle = color;
    ctx.fillText(text, x, y);
}

function generateShotDiagram(scene, shot) {
    const canvas = createCanvas(WIDTH, HEIGHT);
    const ctx = canvas.getContext('2d');

    const shotBlocking = shot.blocking_data || scene.blocking_data;

    // --- 1. Dynamic Bounding Box & Auto-Scaling ---
    let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
    
    const trackPoint = (pos) => {
        if (!pos) return;
        minX = Math.min(minX, pos[0]); maxX = Math.max(maxX, pos[0]);
        minY = Math.min(minY, pos[1]); maxY = Math.max(maxY, pos[1]);
    };

    shotBlocking.actors.forEach(a => trackPoint(a.position));
    shotBlocking.props.forEach(p => trackPoint(p.position));
    if (shotBlocking.camera) trackPoint(shotBlocking.camera.position);

    const pad = 1.5; 
    minX -= pad; maxX += pad; minY -= pad; maxY += pad;

    const sceneW = maxX - minX;
    const sceneH = maxY - minY;

    const drawAreaW = WIDTH - 100;
    const drawAreaH = HEIGHT - 180;

    const SCALE = Math.min(drawAreaW / sceneW, drawAreaH / sceneH);
    
    const bboxCenterX = (minX + maxX) / 2;
    const bboxCenterY = (minY + maxY) / 2;
    const visualCenterX = WIDTH / 2;
    const visualCenterY = (HEIGHT / 2) + 40;

    function toCanvas(x, y) {
        return {
            cx: visualCenterX + (x - bboxCenterX) * SCALE,
            cy: visualCenterY - (y - bboxCenterY) * SCALE 
        };
    }

    // --- 2. Draw Background & Infinite Grid ---
    ctx.fillStyle = COLORS.bg;
    ctx.fillRect(0, 0, WIDTH, HEIGHT);

    ctx.fillStyle = COLORS.white;
    ctx.fillRect(20, 120, WIDTH - 40, HEIGHT - 140);
    ctx.strokeStyle = COLORS.darkBlue;
    ctx.lineWidth = 2;
    ctx.strokeRect(20, 120, WIDTH - 40, HEIGHT - 140);

    const origin = toCanvas(0, 0);
    ctx.strokeStyle = COLORS.grid;
    ctx.lineWidth = 1;
    
    const startX = origin.cx % SCALE;
    for (let x = startX; x <= WIDTH - 20; x += SCALE) {
        if (x > 20) { ctx.beginPath(); ctx.moveTo(x, 120); ctx.lineTo(x, HEIGHT - 20); ctx.stroke(); }
    }
    
    const startY = origin.cy % SCALE;
    for (let y = startY; y <= HEIGHT - 20; y += SCALE) {
        if (y > 120) { ctx.beginPath(); ctx.moveTo(20, y); ctx.lineTo(WIDTH - 20, y); ctx.stroke(); }
    }

    // --- 3. Draw Props (SHAPES ONLY) ---
    shotBlocking.props.forEach(prop => {
        const { cx, cy } = toCanvas(prop.position[0], prop.position[1]);
        ctx.fillStyle = COLORS.grid;
        ctx.strokeStyle = COLORS.darkBlue;
        ctx.lineWidth = 2;

        if (prop.id === "DINING_TABLE") {
            const w = (scene.blocking_data.props.find(p => p.id === "DINING_TABLE").dimensions[0]) * SCALE;
            const h = (scene.blocking_data.props.find(p => p.id === "DINING_TABLE").dimensions[1]) * SCALE;
            ctx.fillRect(cx - w/2, cy - h/2, w, h);
            ctx.strokeRect(cx - w/2, cy - h/2, w, h);
        } else {
            ctx.beginPath();
            ctx.arc(cx, cy, 6, 0, Math.PI * 2);
            ctx.fill();
            ctx.stroke();
        }
    });

    // --- 4. Draw Actors (SHAPES ONLY) ---
    shotBlocking.actors.forEach(actor => {
        const { cx, cy } = toCanvas(actor.position[0], actor.position[1]);
        
        ctx.save();
        ctx.translate(cx, cy);
        
        const rotRad = (actor.orientation - 90) * Math.PI / 180;
        ctx.rotate(rotRad);

        ctx.fillStyle = COLORS.darkBlue;
        ctx.beginPath();
        ctx.ellipse(0, 0, 20, 30, 0, 0, Math.PI * 2);
        ctx.fill();

        ctx.fillStyle = COLORS.bg;
        ctx.beginPath();
        ctx.arc(0, 0, 12, 0, Math.PI * 2);
        ctx.fill();
        ctx.strokeStyle = COLORS.darkBlue;
        ctx.stroke();

        ctx.fillStyle = COLORS.darkBlue;
        ctx.beginPath();
        ctx.moveTo(35, 0); ctx.lineTo(25, -10); ctx.lineTo(25, 10);
        ctx.fill();

        ctx.restore();
    });

    // --- 5. Draw Camera (SHAPES ONLY) ---
    if (shotBlocking.camera) {
        const cam = shotBlocking.camera;
        const { cx, cy } = toCanvas(cam.position[0], cam.position[1]);
        
        ctx.save();
        ctx.translate(cx, cy);
        
        let finalYawRad;
        if (shot.blocking_anchor) {
            let targetPos = null;
            const targetActor = shotBlocking.actors.find(a => a.id === shot.blocking_anchor);
            const targetProp = shotBlocking.props.find(p => p.id === shot.blocking_anchor);
            
            if (targetActor) targetPos = targetActor.position;
            else if (targetProp) targetPos = targetProp.position;

            if (targetPos) {
                const dx = targetPos[0] - cam.position[0];
                const dy = targetPos[1] - cam.position[1];
                const calculatedYaw = Math.atan2(dx, dy); 
                finalYawRad = calculatedYaw - (Math.PI / 2);
            } else {
                finalYawRad = (cam.yaw - 90) * Math.PI / 180;
            }
        } else {
            finalYawRad = (cam.yaw - 90) * Math.PI / 180;
        }

        ctx.rotate(finalYawRad);

        ctx.strokeStyle = COLORS.cameraAccent;
        ctx.lineWidth = 1.5; 
        ctx.setLineDash([5, 5]);
        const fovRad = (cam.fov) * Math.PI / 180;
        const sightDistance = SCALE * 3;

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

        ctx.fillStyle = COLORS.cameraAccent;
        ctx.fillRect(-15, -10, 30, 20);
        
        ctx.beginPath();
        ctx.moveTo(15, -10); ctx.lineTo(30, -15); ctx.lineTo(30, 15); ctx.lineTo(15, 10);
        ctx.fill();

        ctx.beginPath(); ctx.arc(-5, -15, 8, 0, Math.PI * 2); ctx.fill();
        ctx.beginPath(); ctx.arc(10, -15, 8, 0, Math.PI * 2); ctx.fill();

        ctx.restore();
    }

    // --- 6. Draw Text Labels (Rendered last so they stay on top) ---
    shotBlocking.props.forEach(prop => {
        const { cx, cy } = toCanvas(prop.position[0], prop.position[1]);
        if (prop.id === "DINING_TABLE") {
            drawText(ctx, "DINING_TABLE", cx, cy - 5, 12, 'center', COLORS.darkBlue, true, true);
        } else {
            drawText(ctx, prop.id, cx, cy - 15, 10, 'center', COLORS.darkBlue, false, true);
        }
    });

    shotBlocking.actors.forEach(actor => {
        const { cx, cy } = toCanvas(actor.position[0], actor.position[1]);
        drawText(ctx, `'${actor.id}'`, cx, cy - 40, 14, 'center', COLORS.black, true, true);
    });

    // --- 7. Draw Top Header UI ---
    ctx.fillStyle = COLORS.white;
    ctx.fillRect(20, 20, WIDTH - 40, 80);
    ctx.strokeStyle = COLORS.darkBlue;
    ctx.lineWidth = 2;
    ctx.strokeRect(20, 20, WIDTH - 40, 80);
    
    ctx.beginPath(); ctx.moveTo(20, 45); ctx.lineTo(WIDTH - 20, 45); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(20, 70); ctx.lineTo(WIDTH - 20, 70); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(WIDTH / 2, 20); ctx.lineTo(WIDTH / 2, 45); ctx.stroke();

    drawText(ctx, `MOVIE: ${movieData.metadata.title}`, 30, 38, 14, 'left', COLORS.black, true);
    
    // UPDATED: Added yaw_angle_degrees to the camera details in the header
    if (shot.camera) {
        const camDetails = `CAMERA: C1 - ${shot.camera.shot_type} (${shot.camera.camera_movement}, ${shot.camera.focal_length}, ${shot.camera.aperture}, Yaw: ${shot.camera.yaw_angle_degrees}°)`;
        drawText(ctx, camDetails, WIDTH / 2 + 10, 38, 14, 'left', COLORS.black, true);
    }
    
    drawText(ctx, `SCENE ${scene.scene_id.split('_')[1]}: ${scene.situational_setup.split('.')[0]}`, 30, 63, 14, 'left', COLORS.black, true);
    drawText(ctx, `SHOT ${shot.shot_id.split('_')[1]}: ${shot.camera.shot_type} (${shot.visual_details.split('.')[0]})`, 30, 88, 14, 'left', COLORS.black, true);

    const buffer = canvas.toBuffer('image/jpeg', { quality: 0.95 });
    const filename = `diagrams/diagram_${scene.scene_id}_${shot.shot_id}.jpg`;
    fs.writeFileSync(filename, buffer);
    console.log(`Generated: ${filename}`);
}

if (!fs.existsSync('./')) fs.mkdirSync('./');

movieData.scenes.forEach(scene => {
    scene.shots.forEach(shot => {
        if (shot.blocking_data || scene.blocking_data) {
             generateShotDiagram(scene, shot);
        }
    });
});
