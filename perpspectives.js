// https://gemini.google.com/app/2c9772bd6423761b

// Upscale (1080): ffmpeg -i input720.mp4 -vf scale=1920:1080:flags=lanczos video.mp4
// Upscale (4K): ./Video2X-x86_64.AppImage -i input720.mp4 -o video.mp4 -p realesrgan -s 3 --realesrgan-model realesr-animevideov3 -e crf=17 -e preset=slow

const ffmpeg = require('fluent-ffmpeg');
const path = require('path');
const fs = require('fs');

async function generateLocationLookbook(inputImage, outputFolder) {
    // Ensure the output directory exists
    if (!fs.existsSync(outputFolder)) {
        fs.mkdirSync(outputFolder, { recursive: true });
    }

    // 45-degree increments (0, 45, 90, 135, 180, 225, 270, 315)
    const angles = Array.from({ length: 8 }, (_, i) => i * 45);

    console.log(`🚀 Starting extraction of 8 views from ${inputImage}...`);

    const tasks = angles.map((yaw) => {
        // Map 0-360 to FFmpeg's preferred -180 to 180 range
        const normalizedYaw = yaw > 180 ? yaw - 360 : yaw;
        const fileName = `view_${yaw.toString().padStart(3, '0')}.png`;
        const outputPath = path.join(outputFolder, fileName);

        return new Promise((resolve, reject) => {
            ffmpeg(inputImage)
                .videoFilters([
                    {
                        filter: 'v360',
                        options: {
                            input: 'e',            // equirectangular
                            output: 'rectilinear',   // flat perspective
                            yaw: normalizedYaw,
                            pitch: 0,              // looking straight ahead
                            h_fov: 90,             // standard wide angle
                            v_fov: 60,             // standard 16:9 ratio feel
                            w: 1920,
                            h: 1080
                        }
                    }
                ])
                .on('error', (err) => {
                    console.error(`❌ Error at ${yaw}°:`, err.message);
                    reject(err);
                })
                .on('end', () => {
                    console.log(`✅ Generated ${fileName} (${yaw}°)`);
                    resolve();
                })
                .save(outputPath);
        });
    });

    await Promise.all(tasks);
    console.log('\n🎬 Lookbook complete! 8 consistent background plates are ready.');
}

// Run it
generateLocationLookbook('lab_360_upscayl_4x_ultrasharp.png', './output');
