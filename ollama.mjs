import ollama from 'ollama';
import fs from 'fs';

async function analyzeImage() {
  // 1. Read the image and convert it to a Base64 string
  const imageAsBase64 = fs.readFileSync('/home/leon/Downloads/shots/output/final_production/comfy_assets/image_00010_.png', 'base64');

  try {
    // 2. Send the request
    const response = await ollama.chat({
      model: 'gemma4',
      messages: [{
        role: 'user',
        content: 'Does this image contain any text?',
        images: [imageAsBase64] 
      }]
    });

    // 3. Print the response
    console.log(response.message.content);
    
  } catch (error) {
    console.error("Error communicating with Ollama:", error);
  }
}

analyzeImage();
