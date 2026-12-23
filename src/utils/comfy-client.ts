import axios from 'axios';
import WebSocket from 'ws';
import { v4 as uuidv4 } from 'uuid';

export interface ComfyConfig {
  baseUrl: string;
}

/**
 * Client for interacting with the local ComfyUI API.
 */
export class ComfyClient {
  private clientId: string;
  private baseUrl: string;
  private wsUrl: string;
  private ws: WebSocket | null = null;
  private resolvers: Map<string, (value: any) => void> = new Map();
  private rejecters: Map<string, (reason?: any) => void> = new Map();

  constructor(config: ComfyConfig) {
    const rawUrl = (config && config.baseUrl) ? config.baseUrl : 'http://localhost:8188';
    this.baseUrl = rawUrl.replace(/\/$/, '');
    this.wsUrl = this.baseUrl.replace(/^http/, 'ws') + '/ws';
    this.clientId = uuidv4();
  }

  private async ensureConnected(): Promise<void> {
    if (this.ws && (this.ws.readyState === WebSocket.OPEN || this.ws.readyState === WebSocket.CONNECTING)) {
      return;
    }

    return new Promise((resolve, reject) => {
      this.ws = new WebSocket(`${this.wsUrl}?clientId=${this.clientId}`);

      this.ws.on('message', (data) => {
        try {
          const message = JSON.parse(data.toString());
          if (message.type === 'executing' && message.data.node === null) {
            const promptId = message.data.prompt_id;
            const resolver = this.resolvers.get(promptId);
            if (resolver) {
              resolver(true);
              this.resolvers.delete(promptId);
              this.rejecters.delete(promptId);
            }
          }
          if (message.type === 'execution_error') {
            const promptId = message.data.prompt_id;
            const rejecter = this.rejecters.get(promptId);
            if (rejecter) {
              rejecter(new Error(`ComfyUI Execution Error: ${message.data.exception_message}`));
              this.resolvers.delete(promptId);
              this.rejecters.delete(promptId);
            }
          }
        } catch (e) {
          // Ignore parse errors for non-JSON or unrelated messages
        }
      });

      this.ws.on('open', () => resolve());
      this.ws.on('error', (err) => reject(err));
      this.ws.on('close', () => {
        this.ws = null;
      });
    });
  }

  async queuePrompt(workflow: any): Promise<string> {
    const response = await axios.post(`${this.baseUrl}/prompt`, {
      prompt: workflow,
      client_id: this.clientId
    }, { timeout: 60000 });
    return response.data.prompt_id;
  }

  /**
   * Uploads a file to the ComfyUI server.
   * @param buffer The file content as a Buffer.
   * @param filename The name to give the file on the server.
   * @returns A promise that resolves to the server response.
   */
  async uploadFile(buffer: Buffer, filename: string): Promise<unknown> {
    const formData = new FormData();
    const blob = new Blob([new Uint8Array(buffer)]);
    formData.append('image', blob, filename);
    formData.append('overwrite', 'true');

    const response = await axios.post(`${this.baseUrl}/upload/image`, formData, {
      headers: {
        'Content-Type': 'multipart/form-data'
      }
    });
    return response.data;
  }

  /**
   * Downloads a file from the ComfyUI server.
   * @param filename The name of the file to download.
   * @param subfolder The subfolder where the file is located.
   * @param type The type of file (e.g., 'output', 'input', 'temp').
   * @returns A promise that resolves to the file content as a Buffer.
   */
  async getFile(filename: string, subfolder: string = '', type: string = 'output'): Promise<Buffer> {
    const response = await axios.get(`${this.baseUrl}/view`, {
      params: { filename, subfolder, type },
      responseType: 'arraybuffer'
    });
    return Buffer.from(response.data);
  }

  async reboot(): Promise<void> {
    console.log('🔄 Clearing ComfyUI VRAM/RAM resources (/free)...');
    await this.close();
    try {
      await axios.post(
        `${this.baseUrl}/free`,
        { unload_models: true, free_memory: true },
        { timeout: 10000 }
      );
      await new Promise(r => setTimeout(r, 2000));
    } catch (error) {
      console.warn(`⚠️ Could not reach ComfyUI /free endpoint (${error instanceof Error ? error.message : error}).`);
    }
  }

  /**
   * Clears execution caches in ComfyUI while keeping loaded model weights resident in memory.
   */
  async freeCache(): Promise<void> {
    console.log('🧹 Clearing ComfyUI execution cache (/free, keeping models resident)...');
    await this.close();
    try {
      await axios.post(
        `${this.baseUrl}/free`,
        { unload_models: false, free_memory: true },
        { timeout: 10000 }
      );
    } catch (error) {
      console.warn(`⚠️ Could not reach ComfyUI /free endpoint (${error instanceof Error ? error.message : error}).`);
    }
  }

  setNodeParameter(workflow: any, nodeId: string, key: string, value: any): void {
    if (!workflow[nodeId]) {
      throw new Error(`Node ${nodeId} not found in workflow`);
    }
    if (!workflow[nodeId].inputs) {
      workflow[nodeId].inputs = {};
    }
    workflow[nodeId].inputs[key] = value;
  }

  async waitForCompletion(promptId: string, timeoutMs: number = 900000): Promise<any> {
    try {
      const history = await this.getHistory(promptId);
      if (history) return true;
    } catch {
      // Not in history yet
    }

    try {
      await this.ensureConnected();
      
      return await new Promise((resolve, reject) => {
        const timeout = setTimeout(async () => {
          this.resolvers.delete(promptId);
          this.rejecters.delete(promptId);
          
          try {
            const history = await this.getHistory(promptId);
            if (history) {
              resolve(true);
            } else {
              reject(new Error(`Timeout waiting for prompt ${promptId} after ${timeoutMs}ms`));
            }
          } catch {
            reject(new Error(`Timeout waiting for prompt ${promptId} after ${timeoutMs}ms`));
          }
        }, timeoutMs);

        this.resolvers.set(promptId, (val) => {
          clearTimeout(timeout);
          resolve(val);
        });
        this.rejecters.set(promptId, (err) => {
          clearTimeout(timeout);
          reject(err);
        });

        // Check history one last time now that resolvers are set to prevent WebSocket race condition
        this.getHistory(promptId).then(history => {
          if (history) {
            const resolver = this.resolvers.get(promptId);
            if (resolver) {
              resolver(true);
              this.resolvers.delete(promptId);
              this.rejecters.delete(promptId);
            }
          }
        }).catch(() => {});
      });
    } catch (err) {
      console.warn(`WebSocket failed, falling back to polling for ${promptId}`);
      return this.pollForCompletion(promptId, timeoutMs);
    }
  }

  private async pollForCompletion(promptId: string, timeoutMs: number): Promise<any> {
    const start = Date.now();
    while (Date.now() - start < timeoutMs) {
      try {
        const history = await this.getHistory(promptId);
        if (history) return true;
      } catch {
        // Not done yet
      }
      await new Promise(r => setTimeout(r, 5000));
    }
    throw new Error(`Polling timeout for prompt ${promptId}`);
  }

  async getHistory(promptId: string): Promise<any> {
    const response = await axios.get(`${this.baseUrl}/history/${promptId}`, { timeout: 10000 });
    if (response.data && response.data[promptId]) {
      return response.data[promptId];
    }
    return null;
  }

  async close(): Promise<void> {
    if (this.ws) {
      this.ws.close();
      this.ws = null;
    }
  }
}
