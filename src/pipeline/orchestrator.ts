import { LLMProvider, ImageProvider, AudioProvider, VideoProvider, VisionProvider, SceneShot, ImageProviderOptions } from '../types/providers';
import { NssContentParser } from './nss-content-parser';
import { MovieSequence, MovieShot, MovieSequenceSchema, MovieScene } from '../schemas/movie-document';
import { ProjectMetadata } from '../types/metadata';
import { VaultManager } from '../utils/vault-manager';
import { VoiceSelector } from '../utils/voice-selector';
import { ShotAssembler } from '../utils/shot-assembler';
import { ImageValidator } from '../utils/image-validator';
import { deriveCinematicLook } from '../utils/cinematic-utils';
import { OllamaVisionProvider } from './providers/ollama-vision-provider';
import { BlockingRenderer } from '../utils/blocking-renderer';
import { ContinuityManager } from '../utils/continuity-manager';
import { ScriptValidator, ValidationResult } from '../utils/script-validator';
import { json2spec } from '../pipelines/blender3d/json2spec';
import { Stylist } from '../pipelines/blender3d/stylist';
import { Motion } from '../pipelines/blender3d/motion';
import { TemplateCatalog } from '../pipelines/blender3d/TemplateCatalog';
import { ArchetypeMatcher } from '../pipelines/blender3d/ArchetypeMatcher';
import { StandingSetCatalog } from '../pipelines/blender3d/StandingSetCatalog';
import { StandingSetMatcher, StandingSetMatch } from '../pipelines/blender3d/StandingSetMatcher';
import { BlockingPatternMatcher } from '../pipelines/blender3d/BlockingPatternMatcher';
import { GeminiLLMProvider } from './providers/gemini-llm-provider';
import { MannequinEditor } from './mannequin-editor';
import { DramaticDirector } from './dramatic-director';
import { CoverageValidator } from './coverage-validator';
import { SceneCoverageReport } from '../schemas/coverage-report';
import { VideoType } from '../types/video-type';
import fs from 'node:fs/promises';
import path from 'node:path';
import { exec } from 'node:child_process';
import { promisify } from 'node:util';
import { PromptSanitizer } from '../utils/prompt-sanitizer';
import { PromptOptimizer } from './prompt-optimizer';
import { VideoModel, VideoUpscalerEngine, isVeoModel, isGeminiOmniModel, isMiniMaxH3Model, isLTX25Model, resolveVideoUpscaleConfig } from '../types/video-model';
import { ImageModel } from '../types/image-model';

const execPromise = promisify(exec);
const execAsync = async (cmd: string, opts?: any): Promise<{ stdout: string; stderr: string }> => {
  const res = await execPromise(cmd, { maxBuffer: 50 * 1024 * 1024, ...opts });
  return {
    stdout: typeof res.stdout === 'string' ? res.stdout : res.stdout.toString('utf8'),
    stderr: typeof res.stderr === 'string' ? res.stderr : res.stderr.toString('utf8'),
  };
};

/**
 * Main orchestrator for the Shots cinematic pipeline.
 */
export class Orchestrator {
  private parser: NssContentParser;
  private vaultManager?: VaultManager;
  private voiceSelector: VoiceSelector;
  private shotAssembler: ShotAssembler;
  private imageValidator: ImageValidator;
  private visionProvider: VisionProvider;
  private blockingRenderer: BlockingRenderer;
  private continuityManager: ContinuityManager;
  private scriptValidator: ScriptValidator;
  private stylist?: Stylist;
  private motion?: Motion;
  private promptOptimizer: PromptOptimizer;

  private readonly BLOCKING_STYLE = `
    STRICT VISUAL STYLE REQUIREMENT: Minimalist 2D technical diagram and blueprint.
    - Pure white background (#FFFFFF) with sharp black line drawings.
    - 2D top-down overhead perspective only. No 3D rendering, no realistic shading, no textures, no gradients.
    - Actors as simple labeled circles (e.g. "ACTOR A", "ACTOR B").
    - Props and furniture as simple black outline rectangles.
    - Exactly ONE camera icon showing Field of View cone.
    - Include just the essential text for character, camera placement, and camera shot information.
  `;

  // Cache for pre-production buffers
  private characterBuffers: Map<string, Buffer> = new Map();
  private propBuffers: Map<string, Buffer> = new Map();
  private globalBlockingBuffers: Map<string, Buffer> = new Map();
  private blockingStyleBuffer?: Buffer;
  private characterSheetStyleBuffer?: Buffer;


  // Shot type reference maps
  private shotTypeImageMap: Map<string, string> = new Map();
  private shotTypeDescriptionMap: Map<string, string> = new Map();
  private shotTypeBuffers: Map<string, Buffer> = new Map();

  private thinkingLlmProvider: LLMProvider;
  private fastLlmProvider: LLMProvider;

  constructor(
    private llmProvider: LLMProvider,
    private imageProvider?: ImageProvider,
    private audioProvider?: AudioProvider,
    private videoProvider?: VideoProvider,
    private outputBaseDir: string = './output',
    visionProvider?: VisionProvider,
    options?: { optimizePrompts?: boolean; promptOptimizer?: PromptOptimizer; thinkingLlmProvider?: LLMProvider; fastLlmProvider?: LLMProvider }
  ) {
    this.thinkingLlmProvider = options?.thinkingLlmProvider || llmProvider;
    this.fastLlmProvider = options?.fastLlmProvider || llmProvider;
    this.parser = new NssContentParser(this.thinkingLlmProvider);
    this.voiceSelector = new VoiceSelector(llmProvider);
    this.shotAssembler = new ShotAssembler();
    this.imageValidator = new ImageValidator(llmProvider.apiKey!);
    this.visionProvider = visionProvider || new OllamaVisionProvider();
    this.blockingRenderer = new BlockingRenderer();
    this.continuityManager = new ContinuityManager();
    this.scriptValidator = new ScriptValidator();
    this.promptOptimizer = options?.promptOptimizer || new PromptOptimizer(this.fastLlmProvider, {
      enabled: options?.optimizePrompts !== false,
    });
  }

  private async loadShotTypeReferences(): Promise<void> {
    if (this.shotTypeImageMap.size > 0) return; // Already loaded

    try {
      let imagesRaw: string | Buffer | undefined;
      try {
        imagesRaw = await fs.readFile('references/shot_images.txt', 'utf8');
      } catch (e) {
        console.warn('  ⚠️ Could not find references/shot_images.txt');
      }

      if (imagesRaw) {
        const imagesContent = typeof imagesRaw === 'string' ? imagesRaw : imagesRaw.toString('utf8');
        const lines = imagesContent.split('\n').filter(l => l.trim());
        for (const line of lines) {
          const lastColonIndex = line.lastIndexOf(':');
          if (lastColonIndex === -1) continue;
          const type = line.substring(0, lastColonIndex).trim();
          const pathPart = line.substring(lastColonIndex + 1).trim();
          const pathMatch = pathPart.match(/'([^']+)'/);
          if (pathMatch) {
            const imagePath = pathMatch[1].replace(/^@/, '');
            this.shotTypeImageMap.set(type, imagePath);
            try {
              this.shotTypeBuffers.set(type, await fs.readFile(imagePath));
            } catch (e) {
              console.warn(`  ⚠️ Could not load shot reference image: ${imagePath}`);
            }
          }
        }
      }

      let shotsRaw: string | Buffer | undefined;
      try {
        shotsRaw = await fs.readFile('references/movie_shots.md', 'utf8');
      } catch (e) {
        console.warn('  ⚠️ Could not find references/movie_shots.md');
      }

      if (shotsRaw) {
        const shotsContent = typeof shotsRaw === 'string' ? shotsRaw : shotsRaw.toString('utf8');
        const shotLines = shotsContent.split('\n');
        for (const line of shotLines) {
          const match = line.match(/^([^:]+):\\\*\\\*\s*(.*)/);
          if (match) {
            this.shotTypeDescriptionMap.set(match[1].trim(), match[2].trim());
          }
        }
      }
      console.log(`✅ Loaded ${this.shotTypeImageMap.size} shot type images and ${this.shotTypeDescriptionMap.size} descriptions.`);
    } catch (error) {
      console.warn('⚠️ Unexpected error loading shot type reference files:', error);
    }
  }

  private findBestShotTypeMatch(target?: string): string | null {
    if (!target) return null;
    const normalize = (s: string) => s.toLowerCase().replace(/[^a-z0-9]/g, ' ');
    const normTarget = normalize(target).split(/\s+/).filter(x => x.length > 1);

    if (normTarget.length === 0) return null;

    let bestMatch: string | null = null;
    let maxOverlap = 0;

    for (const key of this.shotTypeImageMap.keys()) {
      const normKey = normalize(key).split(/\s+/).filter(x => x.length > 1);
      const overlap = normTarget.filter(t => normKey.includes(t)).length;
      if (overlap > maxOverlap) {
        maxOverlap = overlap;
        bestMatch = key;
      }
    }
    return maxOverlap > 0 ? bestMatch : null;
  }

  private async generateValidatedImage(prompt: string, options?: ImageProviderOptions, maxRetries: number = 1): Promise<Buffer> {
    if (!this.imageProvider) throw new Error('ImageProvider not configured');
    return await this.imageProvider.generateImage(prompt, options);
  }

  async parseScript(markdown: string, metadata?: ProjectMetadata): Promise<MovieSequence> {
    console.log('🎬 Starting Phase 1: Script Parsing & Breakdown...');
    let sequence = await this.parser.parse(markdown, metadata);

    // --- Script Validator (deterministic rule checks) ---
    const expectedDialogues = this.parser.getExpectedDialogues();
    let validationResult = this.scriptValidator.validate(sequence, expectedDialogues);
    this.logValidationResult(validationResult);

    if (!validationResult.valid) {
      const errorFeedback = validationResult.issues
        .filter(i => i.severity === 'error')
        .map(i => `[${i.rule}] ${i.message}`)
        .join('; ');
      console.log('  🔄 Running LLM refinement pass to fix validation errors...');

      try {
        sequence = await this.parser.refineSequence(sequence, metadata, `VALIDATION ERRORS: ${errorFeedback}`);

        // Re-validate after refinement
        validationResult = this.scriptValidator.validate(sequence, this.parser.getExpectedDialogues());
        this.logValidationResult(validationResult);
      } catch (refineError) {
        const errMsg = refineError instanceof Error ? refineError.message : String(refineError);
        const errName = refineError instanceof Error ? refineError.name : 'Unknown';
        if (errName === 'MaxTokensError') {
          console.warn('  ⚠️ Refinement exceeded token limit for this sequence. Skipping LLM refinement.');
        } else {
          console.warn(`  ⚠️ Refinement failed (${errName}): ${errMsg.substring(0, 200)}. Skipping LLM refinement.`);
        }
      }

      if (!validationResult.valid) {
        const remaining = validationResult.issues.filter(i => i.severity === 'error');
        console.error(`  ❌ ${remaining.length} validation error(s) persist after refinement. Proceeding with warnings.`);
        // Log but don't throw — allow pipeline to continue so the user can inspect the output
      }
    }

    // --- Geometric continuity checks (180° rule for blocking_data scenes) ---
    let retries = 0;
    const maxRetries = 1;

    while (retries <= maxRetries) {
      try {
        console.log('⚖️ Performing strict cinematic validation...');
        this.continuityManager.validateSequence(sequence);
        return sequence;
      } catch (error) {
        if (error instanceof Error && error.message.includes('Cinematic Violation') && retries < maxRetries) {
          console.warn(`  ⚠️ ${error.message}`);
          console.log(`  🔄 Attempting refinement pass ${retries + 1}/${maxRetries}...`);
          sequence = await this.parser.refineSequence(sequence, metadata, error.message);
          retries++;
        } else {
          throw error;
        }
      }
    }

    return sequence;
  }

  /**
   * Logs all validation issues with appropriate severity indicators.
   */
  private logValidationResult(result: ValidationResult): void {
    if (result.issues.length === 0) {
      console.log('  ✅ All script validation rules passed.');
      return;
    }
    for (const issue of result.issues) {
      const icon = issue.severity === 'error' ? '❌' : '⚠️';
      const shotCtx = issue.shot_id ? ` (${issue.shot_id})` : '';
      console.log(`  ${icon} [${issue.rule}] ${issue.scene_id}${shotCtx}: ${issue.message}`);
    }
  }

  private async saveSequence(movieDir: string, sequence: any): Promise<void> {
    const seqPath = path.join(movieDir, 'movie_sequence.json');
    try {
      const raw = await fs.readFile(seqPath, 'utf-8');
      const existing = JSON.parse(raw);

      // Merge characters voice if updated
      if (sequence.characters) {
        for (const fChar of sequence.characters) {
          const char = existing.characters.find((c: any) => c.id === fChar.id);
          if (char && fChar.voice_ref_wav) {
            char.voice_ref_wav = fChar.voice_ref_wav;
          }
        }
      }

      // Merge props reference path if updated
      if (sequence.props) {
        for (const fProp of sequence.props) {
          const prop = existing.props.find((p: any) => p.id === fProp.id);
          if (prop && fProp.reference_path) {
            prop.reference_path = fProp.reference_path;
          }
        }
      }

      // Merge scenes
      if (sequence.scenes) {
        for (const fScene of sequence.scenes) {
          const existingScene = existing.scenes.find((s: any) => s.scene_id === fScene.scene_id);
          if (existingScene) {
            // If the filtered scene has fewer shots, we update only those shots
            for (const fShot of fScene.shots) {
              const shotIdx = existingScene.shots.findIndex((s: any) => s.shot_id === fShot.shot_id);
              if (shotIdx !== -1) {
                existingScene.shots[shotIdx] = fShot;
              } else {
                existingScene.shots.push(fShot);
              }
            }
            // Also merge metadata from scene bible / relational blocking if modified
            if (fScene.scene_bible) {
              existingScene.scene_bible = fScene.scene_bible;
            }
            if (fScene.relational_blocking) {
              existingScene.relational_blocking = fScene.relational_blocking;
            }
            if (fScene.standing_set_id) {
              existingScene.standing_set_id = fScene.standing_set_id;
            }
            if (fScene.standing_set_description) {
              existingScene.standing_set_description = fScene.standing_set_description;
            }
            if (fScene.compiled_slots) {
              existingScene.compiled_slots = fScene.compiled_slots;
            }
          }
        }
      }

      await fs.writeFile(seqPath, JSON.stringify(existing, null, 2));
    } catch {
      // If file does not exist or error reading/parsing, write it directly
      await fs.writeFile(seqPath, JSON.stringify(sequence, null, 2));
    }
  }

  /**
   * Phase 1.5: Dramatic Direction
   * Applies directing best practices to reshape the movie sequence.
   * Uses Movie_Directing_for_Dummies.md and standing set metadata
   * to improve beats, camera angles, character placement, and dramatic intent.
   */
  async dramaticDirection(
    sequence: MovieSequence,
    metadata?: ProjectMetadata,
    options?: { videoType?: VideoType }
  ): Promise<MovieSequence> {
    const videoType = options?.videoType ?? VideoType.MOVIE;
    console.log(`🎭 Starting Phase 1.5: Dramatic Direction (${videoType} mode)...`);
    const movieDir = path.join(this.outputBaseDir, sequence.movie_id);
    await fs.mkdir(movieDir, { recursive: true });

    // Load the directing reference
    let directingReference = '';
    const refFilename = videoType === VideoType.MICRO_DRAMA
      ? 'Micro_Drama_Directing_for_Dummies.md'
      : 'Movie_Directing_for_Dummies.md';
    try {
      const refPath = path.join(process.cwd(), 'references', refFilename);
      directingReference = await fs.readFile(refPath, 'utf-8');
    } catch (e) {
      console.warn(`  ⚠️ Could not load ${refFilename} — proceeding without directing reference.`);
    }

    // Load camera angle framework
    let cameraAngleFramework = '';
    try {
      const frameworkPath = path.join(process.cwd(), 'references', 'camera_angle_framework.md');
      cameraAngleFramework = await fs.readFile(frameworkPath, 'utf-8');
    } catch (e) {
      // Optional — proceed without it
    }

    // Load Spielberg references for MOVIE mode
    let spielbergReference = '';
    if (videoType === VideoType.MOVIE) {
      try {
        const processPath = path.join(process.cwd(), 'references', 'Spielberg_Process.md');
        const craftPath = path.join(process.cwd(), 'references', 'Steven_Spielberg_Craft.md');
        const processContent = await fs.readFile(processPath, 'utf-8');
        const craftContent = await fs.readFile(craftPath, 'utf-8');
        spielbergReference = `${processContent}\n\n---\n\n${craftContent}`;
      } catch (e) {
        console.warn(`  ⚠️ Could not load Spielberg references — proceeding without them.`);
      }
    }

    // Load standing set catalog
    const standingSetCatalog = new StandingSetCatalog(
      path.resolve('blender/standing_sets_catalog.json')
    );
    await standingSetCatalog.load();

    const director = new DramaticDirector(
      this.thinkingLlmProvider,
      standingSetCatalog,
      directingReference,
      cameraAngleFramework,
      videoType,
      spielbergReference
    );

    const directedSequence = await director.direct(sequence);

    // Save the directed sequence
    await this.saveSequence(movieDir, directedSequence);

    console.log('✅ Phase 1.5 complete.');
    return directedSequence;
  }

  /**
   * Phase 1.75: Editorial Coverage Validation
   * Validates that the directed shot list provides sufficient
   * editorial coverage for a professional edit. Always mutates
   * the sequence by injecting missing coverage shots.
   */
  async editorialCoverage(
    sequence: MovieSequence,
    metadata?: ProjectMetadata
  ): Promise<MovieSequence> {
    console.log('✂️ Starting Phase 1.75: Editorial Coverage Validation...');
    const movieDir = path.join(this.outputBaseDir, sequence.movie_id);
    await fs.mkdir(movieDir, { recursive: true });

    // Load standing set catalog
    const standingSetCatalog = new StandingSetCatalog(
      path.resolve('blender/standing_sets_catalog.json')
    );
    await standingSetCatalog.load();

    const validator = new CoverageValidator(
      this.thinkingLlmProvider,
      standingSetCatalog
    );

    const { sequence: patchedSequence, reports } = await validator.validate(sequence);

    // Save coverage report as diagnostic artifact
    await fs.writeFile(
      path.join(movieDir, 'coverage_report.json'),
      JSON.stringify(reports, null, 2)
    );

    // Save the patched sequence (always mutates)
    await this.saveSequence(movieDir, patchedSequence);

    // Log summary
    let totalInjected = 0;
    for (const report of reports) {
      const gapCount = report.beat_coverage.reduce(
        (sum, b) => sum + b.gaps.length, 0
      ) + report.scene_level_gaps.length;
      totalInjected += report.injected_count;
      console.log(
        `  ✂️ ${report.scene_id}: score ${report.score}/100, ` +
        `${gapCount} gap(s), ${report.injected_count} shot(s) injected ` +
        `(${report.shots_before} → ${report.shots_after})`
      );
    }

    console.log(`✅ Phase 1.75 complete. ${totalInjected} total shot(s) injected.`);
    return patchedSequence;
  }

  private getRunContext(movieDir: string, options?: any): any {
    if (options?.runContext) {
      return options.runContext;
    }
    try {
      const { RunContext } = require('../governance/run-context');
      const ctx = new RunContext(movieDir, '.', options);
      ctx.initialize();
      return ctx;
    } catch (e) {
      console.warn(`[Orchestrator] RunContext initialization failed: ${e}`);
      return null;
    }
  }

  private async saveGateResults(runCtx: any, newResults: any[]): Promise<void> {
    if (!runCtx) return;
    const fsSync = require('fs');
    const pathSync = require('path');
    const gatesPath = pathSync.join(runCtx.governanceDir, 'gates.json');
    let existing = {};
    if (fsSync.existsSync(gatesPath)) {
      try {
        existing = JSON.parse(fsSync.readFileSync(gatesPath, 'utf8'));
      } catch (e) { }
    }
    for (const res of newResults) {
      const key = `${res.phase}_${res.scene_id || 'global'}_${res.shot_id || 'global'}_${res.gate_id}`;
      (existing as any)[key] = res;
      runCtx.trail.recordGate(res);
    }
    fsSync.writeFileSync(gatesPath, JSON.stringify(existing, null, 2));
  }

  private async checkGateEnforcement(runCtx: any, results: any[], phase: string, sceneId: string, shotId?: string): Promise<void> {
    if (!runCtx) return;
    await this.saveGateResults(runCtx, results);

    const isPre = phase === 'block' || phase === 'init';
    const enforcementMode = isPre ? runCtx.config.gatesPreMode : runCtx.config.gatesPostMode;

    const failed = results.find(r => r.status === 'fail');
    if (failed) {
      console.log(`❌ GATE FAILURE [${failed.gate_id}]: ${failed.message}`);
      if (enforcementMode === 'block') {
        const resumeState = {
          halted_at: { phase, scene_id: sceneId, shot_id: shotId },
          reason: failed.message,
          gate_id: failed.gate_id
        };
        const fsSync = require('fs');
        const pathSync = require('path');
        fsSync.writeFileSync(
          pathSync.join(runCtx.governanceDir, 'resume_state.json'),
          JSON.stringify(resumeState, null, 2)
        );
        throw new Error(`[Governance Gate Blocked] Halted at ${phase}/${sceneId}/${shotId || 'global'} due to failed gate: ${failed.gate_id}`);
      } else if (enforcementMode === 'warn') {
        console.warn(`⚠️ [Governance Gate Warning] ${failed.message}`);
      }
    }
  }

  private async waitForStoryboardApproval(scene: MovieScene, runCtx: any, options?: any): Promise<void> {
    if (!runCtx) return;
    if (options?.unattended || runCtx.config.unattended) {
      console.log(`🤖 Unattended mode: Auto-approving storyboard for scene ${scene.scene_id}`);
      return;
    }

    const fsSync = require('fs');
    const pathSync = require('path');
    const appPath = pathSync.join(runCtx.governanceDir, 'approvals.json');

    let approvals: any = {};
    if (fsSync.existsSync(appPath)) {
      try {
        approvals = JSON.parse(fsSync.readFileSync(appPath, 'utf8'));
      } catch (e) { }
    }

    if (!approvals[scene.scene_id] || approvals[scene.scene_id].status === 'approved') {
      approvals[scene.scene_id] = {
        status: 'pending',
        requested_at: new Date().toISOString(),
        shots_to_refine: []
      };
      fsSync.writeFileSync(appPath, JSON.stringify(approvals, null, 2));
    }

    console.log(`\n⏳ Awaiting Storyboard Approval for Scene "${scene.scene_id}"...`);
    console.log(`📡 Open http://localhost:3000 to approve or request refinements.`);

    while (true) {
      await new Promise(resolve => setTimeout(resolve, 5000));
      if (!fsSync.existsSync(appPath)) continue;

      try {
        approvals = JSON.parse(fsSync.readFileSync(appPath, 'utf8'));
        const status = approvals[scene.scene_id]?.status;
        if (status === 'approved') {
          console.log(`✅ Storyboard for scene ${scene.scene_id} APPROVED! Proceeding to motion/video generation...`);
          break;
        } else if (status === 'refine') {
          const refineShotsList = approvals[scene.scene_id]?.shots_to_refine || [];
          console.log(`🔄 Storyboard refinement requested for scene ${scene.scene_id}. Shots: ${refineShotsList.join(', ') || 'all'}`);

          approvals[scene.scene_id].status = 'pending';
          fsSync.writeFileSync(appPath, JSON.stringify(approvals, null, 2));
          break;
        }
      } catch (e) {
        // Ignore file read errors during concurrent write
      }
    }
  }

  async preProduction(sequence: MovieSequence, metadata?: ProjectMetadata, options?: { imagesOnly?: boolean, blockingOnly?: boolean, locationsOnly?: boolean, resolution?: string, noBlockingDiagrams?: boolean, blockingMode?: string, storyboard?: boolean, mannequinEdit?: boolean, renderEngine?: string, imageModel?: string, videoType?: VideoType, runContext?: any, phases?: string, forceRender?: boolean }): Promise<void> {
    console.log('🏗 Starting Phase 2: Pre-Production Asset Generation...');
    const movieDir = path.join(this.outputBaseDir, sequence.movie_id);
    await fs.mkdir(movieDir, { recursive: true });

    const activePhases = options?.phases ? options.phases.split(',') : ['block', 'render', 'style', 'motion'];
    const shouldRender = activePhases.includes('render');

    const runCtx = this.getRunContext(movieDir, options);
    if (runCtx && options) {
      options.runContext = runCtx;
    }

    // Coerce OTS shot types to MCU for micro-dramas at the start of pre-production
    if (options?.videoType === VideoType.MICRO_DRAMA) {
      console.log('🎥 [micro-drama] Coercing all OTS shots in sequence to MCU to avoid foreground shoulder occlusion in 9:16 layout.');
      for (const scene of sequence.scenes || []) {
        if (scene.shots) {
          for (const shot of scene.shots) {
            if (shot.camera && (shot.camera.shot_type === 'OTS' || shot.camera.shot_type.toUpperCase().includes('OTS') || shot.camera.shot_type.toUpperCase().includes('SHOULDER'))) {
              console.log(`  🔄 Coercing shot ${shot.shot_id} camera.shot_type from "${shot.camera.shot_type}" to "MCU"`);
              shot.camera.shot_type = 'MCU';
            }
          }
        }
        if (scene.relational_blocking?.shots) {
          for (const relShot of scene.relational_blocking.shots) {
            if (relShot.shot_type === 'OTS' || (relShot.shot_type as string).toUpperCase().includes('OTS') || (relShot.shot_type as string).toUpperCase().includes('SHOULDER')) {
              console.log(`  🔄 Coercing relational_blocking shot ${relShot.shot_id} shot_type from "${relShot.shot_type}" to "MCU"`);
              relShot.shot_type = 'MCU';
            }
          }
        }
      }
    }

    // Coerce action/non-dialogue shots that are too tight to MS
    for (const scene of sequence.scenes || []) {
      const propIds = new Set((sequence.props || []).map(p => p.id.toUpperCase()));
      const furnitureIds = new Set((scene.relational_blocking?.furniture || []).map((f: any) => f.id.toUpperCase()));

      const isActionInteractionShot = (shot: any) => {
        // 1. Must have no dialogue
        const hasDiag = !!(shot.dialogue && shot.dialogue.text && shot.dialogue.text.trim());
        if (hasDiag) return false;

        // 2. Determine subject and anchor
        const subject = (shot.subject || '').toUpperCase();
        const anchor = (shot.blocking_anchor || shot.target_anchor || '').toUpperCase();

        // 3. Exclude prop or surface insert shots (as tight insert/CU shots of props/surfaces are valid)
        const isPropOrSurf = (val: string) => {
          if (!val) return false;
          if (propIds.has(val) || furnitureIds.has(val)) return true;
          if (val.includes('.SURFACE') || val.includes('.TOP') || val.includes('.LEDGE') || val.includes('.SHELF') || val.includes('.DRAWER') || val.includes('.SLOT')) return true;
          return false;
        };
        if (isPropOrSurf(subject) || isPropOrSurf(anchor)) return false;

        // 4. Must target a zone or furniture representing an action station (excluding doorways/entries/exits)
        const isActionZoneOrFurniture = (val: string) => {
          if (!val) return false;
          const v = val.toLowerCase();
          const hasStationKeyword = v.includes('station') || v.includes('counter') || v.includes('table') ||
            v.includes('desk') || v.includes('shelf') || v.includes('bar') ||
            v.includes('cooler') || v.includes('fridge') || v.includes('freezer') ||
            v.includes('chair') || v.includes('zone');
          const isDoorway = v.includes('door') || v.includes('entry') || v.includes('exit');
          return hasStationKeyword && !isDoorway;
        };

        return isActionZoneOrFurniture(subject) || isActionZoneOrFurniture(anchor);
      };

      if (scene.shots) {
        for (const shot of scene.shots) {
          if (isActionInteractionShot(shot)) {
            const currentType = shot.camera?.shot_type || '';
            if (currentType === 'CU' || currentType === 'ECU' || currentType === 'MCU') {
              console.log(`  🔄 [action-shot-coercion] Coercing shot ${shot.shot_id} camera.shot_type from "${currentType}" to "MS" (action interaction shot at station/furniture)`);
              if (shot.camera) {
                shot.camera.shot_type = 'MS';
              }
            }
          }
        }
      }

      if (scene.relational_blocking?.shots) {
        for (const relShot of scene.relational_blocking.shots) {
          if (isActionInteractionShot(relShot)) {
            const currentType = (relShot.shot_type || '') as string;
            if (currentType === 'CU' || currentType === 'ECU' || currentType === 'MCU') {
              console.log(`  🔄 [action-shot-coercion] Coercing relational_blocking shot ${relShot.shot_id} shot_type from "${currentType}" to "MS" (action interaction shot at station/furniture)`);
              relShot.shot_type = 'MS';
            }
          }
        }
      }
    }

    this.vaultManager = new VaultManager(this.outputBaseDir, sequence.movie_id);
    await this.vaultManager.initialize();

    const apiKey = this.llmProvider.apiKey;
    if (apiKey) {
      if (!options?.storyboard) {
        this.stylist = new Stylist(apiKey, this.outputBaseDir, sequence.movie_id, (options as any)?.imageModel, this.promptOptimizer, (options as any)?.comfyUrl);
      }
      this.motion = new Motion(apiKey, this.promptOptimizer);
    }

    // 0. Load Style References
    await this.loadShotTypeReferences();
    try {
      this.blockingStyleBuffer = await fs.readFile('references/two_people_table_medium.png');
    } catch (error) {
      console.warn('⚠️ Could not load blocking style reference image.');
    }

    // --- 3D Mode Phase 1 & 2 ---
    if (true) { // Always run Blender compiler to generate geometry references
      console.log(`🏗  Running Blender Compiler for Geometry References...`);

      const catalog = new TemplateCatalog('./templates');
      await catalog.load();
      const matcher = new ArchetypeMatcher(this.thinkingLlmProvider as GeminiLLMProvider, catalog);

      const setCatalog = new StandingSetCatalog(path.resolve('blender/standing_sets_catalog.json'));
      await setCatalog.load();
      const setMatcher = setCatalog.isLoaded()
        ? new StandingSetMatcher(this.thinkingLlmProvider as GeminiLLMProvider, setCatalog)
        : null;
      const bpMatcher = setCatalog.isLoaded()
        ? new BlockingPatternMatcher(this.thinkingLlmProvider as GeminiLLMProvider, setCatalog)
        : null;

      for (const scene of sequence.scenes) {
        const outDir = path.join(movieDir, 'blocking_3d', scene.scene_id);
        await fs.mkdir(outDir, { recursive: true });

        // Try Archetype Matching
        let useArchetype = false;
        let binding: any = null;
        try {
          const loc = sequence.locations?.find(l => l.id === scene.location_id);
          const locationPrompt = loc?.location_prompt || scene.situational_setup || '';
          const isCourtroom = (locationPrompt.toLowerCase().includes('court') ||
            scene.location_id.toLowerCase().includes('court') ||
            scene.situational_setup.toLowerCase().includes('court')) &&
            !locationPrompt.toLowerCase().includes('exterior') &&
            !scene.location_id.toLowerCase().includes('exterior') &&
            !scene.situational_setup.toLowerCase().includes('exterior') &&
            !(scene.scene_bible?.loc_tag || '').toLowerCase().startsWith('ext');

          console.log(`  🔍 [archetype] Matching scene ${scene.scene_id}...`);

          // Pre-resolve standing set to inject master cameras into
          // the archetype matcher prompt (the LLM needs to know about
          // them before it assigns cameras to shots).
          // The result is also reused downstream to avoid a duplicate
          // LLM call for standing set matching.
          let preResolvedSetMatch: StandingSetMatch | null = null;
          if (isCourtroom) {
            preResolvedSetMatch = {
              set_id: 'courtroom_main',
              confidence: 1.0,
              alignment_zone: 'defense_lawyer_zone',
              rationale: 'Courtroom force-match'
            };
          } else if (scene.standing_set_id && setCatalog.getSet(scene.standing_set_id)) {
            const setEntry = setCatalog.getSet(scene.standing_set_id);
            const defaultZone = setEntry?.action_zones?.[0]?.name || 'center_zone';
            preResolvedSetMatch = {
              set_id: scene.standing_set_id,
              confidence: 1.0,
              alignment_zone: defaultZone,
              rationale: 'Screenplay pre-defined set'
            };
          } else if (setMatcher) {
            try {
              const preLocPrompt = loc?.location_prompt || scene.situational_setup;
              preResolvedSetMatch = await setMatcher.matchScene(preLocPrompt, scene.situational_setup);
            } catch { /* non-fatal — archetype match will still work without cameras */ }
          }

          const masterCameras = preResolvedSetMatch
            ? setCatalog.getSet(preResolvedSetMatch.set_id)?.master_cameras
            : undefined;
          if (masterCameras && masterCameras.length > 0) {
            console.log(`  📷 [master-cams] Injecting ${masterCameras.length} standing-set cameras from '${preResolvedSetMatch!.set_id}' into archetype prompt`);
          }

          binding = await matcher.matchScene(scene, scene.shots, sequence.props, masterCameras);
          if (runCtx && binding) {
            runCtx.trail.record({
              run_id: runCtx.runId,
              phase: 'block',
              decision_type: 'archetype_match',
              subject: { scene: parseInt(scene.scene_id.replace('scene_', ''), 10) },
              chosen: binding.archetype_id,
              confidence: binding.confidence,
              rule: 'archetype_match_rule'
            });
          }

          if (isCourtroom) {
            console.log(`  ⚖️  [courtroom] Scene identified as courtroom, forcing archetype and standing set to courtroom_main`);
            binding.archetype_id = 'courtroom_main';
            binding.standing_set_id = 'courtroom_main';
            binding.confidence = 1.0;
          }

          if (binding.confidence === undefined || binding.confidence === null) {
            binding.confidence = 1.0;
          }

          if (binding.confidence && binding.confidence >= 0.7) {
            // Normalize archetype ID if there's a minor typo (e.g. "beside_visitor" -> "bedside_visitor")
            const validArchetypeIds = catalog.getAllTemplates().map(t => t.archetype_id);
            if (!validArchetypeIds.includes(binding.archetype_id)) {
              const { nearest } = require('../../scripts/generator/errors');
              const normalized = nearest(binding.archetype_id, validArchetypeIds);
              if (normalized) {
                console.log(`  🔄 [archetype-normalization] Normalizing archetype '${binding.archetype_id}' to '${normalized}'`);
                binding.archetype_id = normalized;
              } else {
                console.warn(`  ⚠️ [archetype-normalization] Matched archetype '${binding.archetype_id}' is not in the catalog, and no close match was found.`);
              }
            }

            console.log(`  ✅ [archetype] Matched to ${binding.archetype_id} (Confidence: ${binding.confidence})`);

            // Standing Set Matching — refine the pre-resolved match
            // now that we know the matched archetype, ensuring physical zone compatibility.
            let setMatch: StandingSetMatch | null = preResolvedSetMatch;
            const hasPredefinedSet = scene.standing_set_id && setCatalog.getSet(scene.standing_set_id);
            if (setMatcher && binding.archetype_id && !isCourtroom && !hasPredefinedSet) {
              try {
                console.log(`  🔄 [standing-set] Refining set match using matched archetype: ${binding.archetype_id}`);
                const refinedMatch = await setMatcher.matchScene(
                  loc?.location_prompt || scene.situational_setup || '',
                  scene.situational_setup || '',
                  binding.archetype_id
                );
                if (refinedMatch) {
                  setMatch = refinedMatch;
                }
              } catch (e) {
                console.warn(`  ⚠️ [standing-set] Failed to refine set match:`, e);
              }
            }

            if (setMatch) {
              console.log(`  🏛  [standing-set] Matched to ${setMatch.set_id} (Confidence: ${setMatch.confidence}) | Alignment Zone: ${setMatch.alignment_zone}`);
              binding.standing_set_id = setMatch.set_id;
              binding.standing_set_alignment_zone = setMatch.alignment_zone;
              if (runCtx) {
                runCtx.trail.record({
                  run_id: runCtx.runId,
                  phase: 'block',
                  decision_type: 'standing_set_match',
                  subject: { scene: parseInt(scene.scene_id.replace('scene_', ''), 10) },
                  chosen: setMatch.set_id,
                  confidence: setMatch.confidence,
                  rule: 'standing_set_match_rule'
                });
              }
            } else {
              console.log(`  ℹ️  [standing-set] No confident match for scene ${scene.scene_id}`);
            }

            if (setMatch) {
              try {
                // Persist standing set match for downstream reference
                await fs.writeFile(
                  path.join(outDir, 'standing_set_match.json'),
                  JSON.stringify(setMatch, null, 2)
                );

                // Override scene_bible wall_anchors with standing set wall_features
                const setEntry = setCatalog.getSet(setMatch.set_id);
                if (setEntry && scene.scene_bible) {
                  const wallFeatures = setEntry.wall_features;
                  if (Object.keys(wallFeatures).length > 0) {
                    // Convert standing set wall_features to wall_anchors format
                    const wallAnchors: Record<string, string[]> = {};
                    for (const [dir, desc] of Object.entries(wallFeatures)) {
                      wallAnchors[dir] = [desc];
                    }
                    scene.scene_bible.wall_anchors = wallAnchors;
                    console.log(`  📐 [standing-set] Overrode wall_anchors with standing set wall_features`);
                  }
                }

                // Tag scene with standing set for downstream prompt enrichment
                scene.standing_set_id = setMatch.set_id;
                scene.standing_set_description = setEntry?.summary || setEntry?.description || '';

                // Blocking Pattern Matching
                const archetypeDef = catalog.getTemplate(binding.archetype_id);
                const isPreposedSet = setEntry && (setEntry as any).set_type === 'preposed';
                if (isPreposedSet) {
                  console.log(`  🎯 [blocking-pattern] Preposed set detected, using pre-baked default positions`);
                  binding.zone_assignments = {};
                  const preposed = (setEntry as any).preposed_actors || {};
                  for (const [slotId, data] of Object.entries(preposed) as any) {
                    const defaultPos = Object.entries(data.positions || {}).find(([_, p]: any) => p.is_default)?.[0] || Object.keys(data.positions || {})[0];
                    if (defaultPos) {
                      binding.zone_assignments[slotId] = defaultPos;
                    }
                  }
                } else if (archetypeDef && archetypeDef.blocking_pattern && bpMatcher) {
                  console.log(`  🎭 [blocking-pattern] Assigning zones for ${binding.archetype_id} in ${setMatch.set_id}...`);
                  try {
                    const zoneMatch = await bpMatcher.matchPattern(
                      archetypeDef,
                      setMatch.set_id,
                      scene.situational_setup
                    );
                    if (zoneMatch && zoneMatch.success) {
                      console.log(`  ✅ [blocking-pattern] Successfully assigned zones`);
                      binding.zone_assignments = zoneMatch.assignments;
                    }
                  } catch (bpErr) {
                    console.warn(`  ⚠️ [blocking-pattern] LLM matcher failed, falling back to deterministic Python matcher: ${bpErr}`);
                  }
                }
              } catch (err: any) {
                console.warn(`  ⚠️ [standing-set] Matching follow-up failed: ${err.message}`);
              }
            }


            // ----- Deterministic actor-to-slot fixup (Actor Overflow Expansion) -----
            // Templates often only specify 2 actor slots (ACTOR_A, ACTOR_B), but
            // scenes may include additional cast members. This step ensures every
            // character appearing in the scene/script is bound to an actor slot.
            const sceneCastIds = new Set<string>();
            if (scene.scene_bible?.cast) {
              for (const c of scene.scene_bible.cast) {
                if (c.id) sceneCastIds.add(c.id);
              }
            }
            if (sequence.characters) {
              for (const c of sequence.characters) {
                if (c.id) sceneCastIds.add(c.id);
              }
            }
            if (scene.shots) {
              for (const s of scene.shots) {
                if (s.dialogue?.speaker_id) sceneCastIds.add(s.dialogue.speaker_id);
                if (s.shot_blocking) {
                  for (const sb of s.shot_blocking) {
                    if (sb.id && !sb.id.startsWith('ACTOR_')) sceneCastIds.add(sb.id);
                  }
                }
              }
            }

            const boundCharIds = new Set(
              Object.values(binding.slots)
                .map((s: any) => s.character_id?.toUpperCase())
                .filter(Boolean)
            );

            const unboundChars = Array.from(sceneCastIds).filter(
              c => !boundCharIds.has(c.toUpperCase())
            );

            if (unboundChars.length > 0) {
              const alphabet = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ';
              let nextSlotIndex = 0;
              for (const charId of unboundChars) {
                while (nextSlotIndex < alphabet.length) {
                  const candidateSlot = `ACTOR_${alphabet[nextSlotIndex]}`;
                  nextSlotIndex++;
                  if (!binding.slots[candidateSlot]) {
                    binding.slots[candidateSlot] = { character_id: charId };
                    console.log(`  📌 [actor-fixup-overflow] ${charId} -> ${candidateSlot}`);
                    break;
                  }
                }
              }
            }


            // ----- Deterministic prop-to-slot fixup -----
            // The LLM often ignores the exact HERO_PROP_N slot names from the
            // template, or only binds a subset of the script's props.  This
            // step deterministically assigns every script prop to a slot.
            const templateDef = catalog.getTemplate(binding.archetype_id);
            const heroPropsMetadata = templateDef?.slots?.hero_props ?? [];
            const heroSlotIds = heroPropsMetadata.map(p => p.id);
            const scriptPropsList = sequence.props ?? [];

            const assetAliases: Record<string, string> = {
              'plain_envelope': 'letter_envelope',
              'envelope': 'letter_envelope',
              'small_envelope': 'letter_envelope',
              'envelope_sarah': 'letter_envelope',
              'cake': 'red_velvet_cake',
              'cake_sarah': 'red_velvet_cake'
            };

            if (heroSlotIds.length > 0 && scriptPropsList.length > 0) {
              const nonHeroSlots: Record<string, any> = {};
              for (const [k, v] of Object.entries(binding.slots)) {
                if (!k.startsWith('HERO_')) {
                  nonHeroSlots[k] = v;
                }
              }

              // 2. Build the canonical slot assignments from script props using distance if coordinates are available
              const newSlots: Record<string, any> = { ...nonHeroSlots };

              // Helper to find spatial offset in relational blocking
              const getPropOffset = (propId: string) => {
                const normPropId = propId.toLowerCase().replace(/[^a-z0-9]/g, '');
                let assetId = propId.toLowerCase();
                if (assetAliases[assetId]) {
                  assetId = assetAliases[assetId];
                }
                const normAssetId = assetId.replace(/[^a-z0-9]/g, '');

                const checkItem = (item: any) => {
                  const itemNormId = item.id.toLowerCase().replace(/[^a-z0-9]/g, '');
                  const itemNormAsset = (item.asset || '').toLowerCase().replace(/[^a-z0-9]/g, '');

                  // Match 1: exact normalized ID
                  if (itemNormId === normPropId) return true;
                  // Match 2: item asset matches our resolved asset
                  if (itemNormAsset === normAssetId) return true;
                  // Match 3: item ID matches resolved asset
                  if (itemNormId === normAssetId) return true;
                  // Match 4: substring matching (e.g. "envelope" in "envelope_unmarked")
                  if (itemNormId.includes(normPropId) || normPropId.includes(itemNormId)) return true;
                  if (itemNormId.includes(normAssetId) || normAssetId.includes(itemNormId)) return true;

                  return false;
                };

                // Resolve hierarchical "on" chains: when a prop sits on another
                // prop (e.g., cake on sarah_plate.top), walk up the parent chain
                // and sum all offset_local values to get the effective table offset.
                const resolveOffset = (item: any, allProps: any[], depth: number = 0): { offset: number[], hasExplicit: boolean } | null => {
                  if (!item || depth > 5) return null; // Guard against cycles
                  const hasExplicit = !!(item.offset_local && Array.isArray(item.offset_local));
                  const ownOffset = hasExplicit ? item.offset_local : [0, 0, 0];

                  const onField = (item.on || '') as string;
                  // Check if "on" references another prop (e.g., "sarah_plate.top")
                  // vs a table/furniture surface (e.g., "restaurant_table.surface")
                  if (onField) {
                    const parentId = onField.split('.')[0];
                    const parentProp = allProps.find((p: any) => p.id === parentId);
                    if (parentProp) {
                      const parentRes = resolveOffset(parentProp, allProps, depth + 1);
                      if (parentRes) {
                        return {
                          offset: [
                            ownOffset[0] + parentRes.offset[0],
                            ownOffset[1] + parentRes.offset[1],
                            (ownOffset[2] || 0) + (parentRes.offset[2] || 0)
                          ],
                          hasExplicit: hasExplicit || parentRes.hasExplicit
                        };
                      }
                    }
                  }
                  return { offset: ownOffset, hasExplicit };
                };

                if (scene.relational_blocking) {
                  const allHandProps = Array.isArray(scene.relational_blocking.hand_props)
                    ? scene.relational_blocking.hand_props
                    : [];
                  if (allHandProps.length > 0) {
                    const hp = allHandProps.find(checkItem);
                    if (hp) {
                      const resolved = resolveOffset(hp, allHandProps);
                      if (resolved && resolved.hasExplicit) {
                        return resolved.offset;
                      }
                    }
                  }
                  if (Array.isArray(scene.relational_blocking.furniture)) {
                    const f = scene.relational_blocking.furniture.find(checkItem);
                    if (f && f.offset_local && Array.isArray(f.offset_local)) {
                      return f.offset_local;
                    }
                  }
                }
                return null;
              };

              const availableSlots = [...heroPropsMetadata];
              const remainingProps = [...scriptPropsList];

              // Smart character-to-prop co-occurrence mapping setup
              const charPositions: Record<string, [number, number]> = {};
              for (const [slotId, slotVal] of Object.entries(binding.slots)) {
                const sVal = slotVal as any;
                if (slotId.startsWith('ACTOR_') && sVal.character_id) {
                  const charId = sVal.character_id;
                  let dir: [number, number] | null = null;

                  // 1. Determine direction from 3D zone assignments if present (actual runtime position)
                  const zoneAss = binding.zone_assignments?.[slotId];
                  if (zoneAss) {
                    const zoneStr = zoneAss.toLowerCase();
                    if (zoneStr.includes('_n_') || zoneStr.endsWith('_n') || zoneStr.includes('north')) {
                      dir = [0, 1];
                    } else if (zoneStr.includes('_s_') || zoneStr.endsWith('_s') || zoneStr.includes('south')) {
                      dir = [0, -1];
                    } else if (zoneStr.includes('_e_') || zoneStr.endsWith('_e') || zoneStr.includes('east')) {
                      dir = [1, 0];
                    } else if (zoneStr.includes('_w_') || zoneStr.endsWith('_w') || zoneStr.includes('west')) {
                      dir = [-1, 0];
                    }
                  }

                  // 2. Fall back to template slot's default position
                  if (!dir) {
                    const actorMeta = templateDef?.slots?.actors?.find(a => a.id === slotId);
                    if (actorMeta && actorMeta.default_position) {
                      const posStr = actorMeta.default_position.toLowerCase();
                      if (posStr.includes('north')) {
                        dir = [0, 1];
                      } else if (posStr.includes('south')) {
                        dir = [0, -1];
                      } else if (posStr.includes('east')) {
                        dir = [1, 0];
                      } else if (posStr.includes('west')) {
                        dir = [-1, 0];
                      } else if (posStr.includes('left')) {
                        dir = [-1, 0];
                      } else if (posStr.includes('right')) {
                        dir = [1, 0];
                      }
                    }
                  }

                  // 3. Fall back to castMember position from Phase 1 script bible
                  if (!dir) {
                    const castMember = scene.scene_bible?.cast?.find((c: any) => c.id === charId);
                    if (castMember && Array.isArray(castMember.position_m)) {
                      dir = [castMember.position_m[0], castMember.position_m[1]];
                    }
                  }

                  if (dir) {
                    charPositions[charId] = dir;
                  }
                }
              }

              const getPropAssociation = (propId: string, promptText: string) => {
                // Priority 1: Check if the relational_blocking hand_prop ID
                // for this script prop contains a character name. The LLM is
                // instructed to embed the owning character's name in the prop
                // ID (e.g. "envelope_sarah"). This is a stronger signal than
                // co-occurrence counting, which breaks for props that move
                // between characters during the scene.
                if (scene.relational_blocking?.hand_props) {
                  const normScriptId = propId.toLowerCase().replace(/[^a-z0-9]/g, '');
                  let resolvedAsset = propId.toLowerCase();
                  if (assetAliases[resolvedAsset]) resolvedAsset = assetAliases[resolvedAsset];
                  const normAsset = resolvedAsset.replace(/[^a-z0-9]/g, '');

                  for (const hp of scene.relational_blocking.hand_props) {
                    const hpAssetNorm = (hp.asset || '').toLowerCase().replace(/[^a-z0-9]/g, '');
                    // Match hand_prop to script prop by asset
                    if (hpAssetNorm === normAsset || hpAssetNorm === normScriptId) {
                      // Check if the hand_prop ID contains a character name
                      const hpId = hp.id.toLowerCase();
                      for (const charId of Object.keys(charPositions)) {
                        if (hpId.includes(charId.toLowerCase())) {
                          console.log(`  📌 [prop-fixup] Character hint from relational_blocking: ${propId} -> ${hp.id} -> near ${charId}`);
                          return charId;
                        }
                      }
                    }
                  }
                }

                // Priority 2: Co-occurrence in visual_details (fallback)
                const keywords = [
                  propId.toLowerCase(),
                  propId.toLowerCase().replace(/_/g, ' '),
                  propId.toLowerCase().split('_').pop() || ''
                ].filter(k => k.length > 2);

                const counts: Record<string, number> = {};
                for (const charId of Object.keys(charPositions)) {
                  counts[charId] = 0;
                }

                for (const shot of scene.shots ?? []) {
                  const text = `${shot.visual_details || ''} ${shot.dialogue?.text || ''}`.toLowerCase();
                  const hasProp = keywords.some(kw => text.includes(kw));
                  if (hasProp) {
                    for (const charId of Object.keys(charPositions)) {
                      const charName = charId.toLowerCase();
                      if (text.includes(charName)) {
                        counts[charId]++;
                      }
                    }
                  }
                }

                let bestChar: string | null = null;
                let maxCount = 0;
                for (const [charId, count] of Object.entries(counts)) {
                  if (count > maxCount) {
                    maxCount = count;
                    bestChar = charId;
                  }
                }
                return bestChar;
              };

              // First pass: match props with known or inferred locations to closest slots
              for (let pIdx = remainingProps.length - 1; pIdx >= 0; pIdx--) {
                const prop = remainingProps[pIdx];
                let offset = getPropOffset(prop.id);
                const associatedChar = getPropAssociation(prop.id, prop.prompt || '');

                if (offset && associatedChar && charPositions[associatedChar]) {
                  // When we have both an LLM-generated offset AND a character
                  // association, the character association is the stronger signal
                  // for direction. The LLM's offset_local often has the sign
                  // flipped (north/south confusion). Use the character's
                  // position to derive the correct offset direction, keeping
                  // the offset's magnitude for lateral placement.
                  const charPos = charPositions[associatedChar];
                  const [ox, oy] = offset;
                  // Flip the Y-component sign to match the character's side
                  // if they disagree (e.g., offset says -Y but char is at +Y).
                  const correctedY = charPos[1] !== 0 ? Math.abs(oy) * Math.sign(charPos[1]) : oy;
                  if (correctedY !== oy) {
                    console.log(`  📌 [prop-fixup] Corrected offset Y for ${prop.id}: ${oy} -> ${correctedY} (associated with ${associatedChar} at Y=${charPos[1]})`);
                  }
                  offset = [ox, correctedY];
                } else if (!offset && associatedChar && charPositions[associatedChar]) {
                  const charPos = charPositions[associatedChar];
                  offset = [charPos[0] * 0.25, charPos[1] * 0.25];
                  console.log(`  📌 [prop-fixup] Inferred spatial position for ${prop.id} near ${associatedChar}: [${offset[0]}, ${offset[1]}]`);
                }

                if (offset) {
                  const [px, py] = offset;
                  let bestSlotIdx = -1;
                  let bestDist = Infinity;

                  for (let sIdx = 0; sIdx < availableSlots.length; sIdx++) {
                    const slot = availableSlots[sIdx];
                    if (slot.default_location && Array.isArray(slot.default_location)) {
                      const [sx, sy] = slot.default_location;
                      const dist = Math.hypot(px - sx, py - sy);
                      if (dist < bestDist) {
                        bestDist = dist;
                        bestSlotIdx = sIdx;
                      }
                    }
                  }

                  if (bestSlotIdx !== -1) {
                    const matchedSlot = availableSlots[bestSlotIdx];
                    let assetId = prop.id.toLowerCase();
                    if (assetAliases[assetId]) {
                      assetId = assetAliases[assetId];
                    }
                    newSlots[matchedSlot.id] = {
                      asset: assetId,
                      description_override: prop.prompt || '',
                      default_location: matchedSlot.default_location,
                    };
                    console.log(`  📌 [prop-fixup-dist] ${prop.id} -> ${matchedSlot.id} (asset: ${assetId}, dist: ${bestDist.toFixed(3)}m)`);

                    // Remove matched slot and prop
                    availableSlots.splice(bestSlotIdx, 1);
                    remainingProps.splice(pIdx, 1);
                  }
                }
              }

              // Fallback pass: match remaining props to remaining slots sequentially
              const matchedCount = Math.min(remainingProps.length, availableSlots.length);
              for (let i = 0; i < matchedCount; i++) {
                const prop = remainingProps[i];
                const matchedSlot = availableSlots[i];
                let assetId = prop.id.toLowerCase();
                if (assetAliases[assetId]) {
                  assetId = assetAliases[assetId];
                }
                newSlots[matchedSlot.id] = {
                  asset: assetId,
                  description_override: prop.prompt || '',
                  default_location: matchedSlot.default_location,
                };
                console.log(`  📌 [prop-fixup-fallback] ${prop.id} -> ${matchedSlot.id} (asset: ${assetId})`);
              }

              // Dynamic overflow slot expansion for any remaining unmatched props
              const leftovers = remainingProps.slice(matchedCount);
              if (leftovers.length > 0) {
                // Find the next available HERO_PROP index from both bound and unbound template slots
                let maxHeroIndex = -1;
                for (const slotId of Object.keys(newSlots)) {
                  const match = slotId.match(/^HERO_PROP_(\d+)$/);
                  if (match) {
                    const idx = parseInt(match[1], 10);
                    if (idx > maxHeroIndex) {
                      maxHeroIndex = idx;
                    }
                  }
                }
                for (const slot of availableSlots) {
                  const match = slot.id.match(/^HERO_PROP_(\d+)$/);
                  if (match) {
                    const idx = parseInt(match[1], 10);
                    if (idx > maxHeroIndex) {
                      maxHeroIndex = idx;
                    }
                  }
                }

                // Append overflow props as new synthetic slots
                for (let i = 0; i < leftovers.length; i++) {
                  const prop = leftovers[i];
                  maxHeroIndex++;
                  const newSlotId = `HERO_PROP_${maxHeroIndex}`;
                  let assetId = prop.id.toLowerCase();
                  if (assetAliases[assetId]) {
                    assetId = assetAliases[assetId];
                  }
                  newSlots[newSlotId] = {
                    asset: assetId,
                    description_override: prop.prompt || '',
                    is_overflow: true,
                  } as any;
                  console.log(`  📌 [prop-fixup-overflow] ${prop.id} -> ${newSlotId} (overflow slot, asset: ${assetId})`);
                }
              }

              (binding as any).slots = newSlots;
              scene.compiled_slots = newSlots;
            }

            // ----- Deterministic INSERT camera fixup -----
            // The LLM often assigns the wrong CAM_insert_hero_N for a shot.
            // Cross-reference each INSERT shot's visual_details against the
            // bound hero prop slots to ensure the correct camera is used.
            const boundHeroProps: Array<{ slotId: string; asset: string; propId: string }> = [];
            for (const [slotId, slotVal] of Object.entries(binding.slots)) {
              if (slotId.startsWith('HERO_PROP_')) {
                const sv = slotVal as { asset?: string };
                if (sv.asset) {
                  // Find the original script prop ID that was bound to this slot
                  const scriptProp = (sequence.props ?? []).find(
                    p => p.id.toLowerCase() === sv.asset || assetAliases[p.id.toLowerCase()] === sv.asset
                  );
                  boundHeroProps.push({
                    slotId,
                    asset: sv.asset,
                    propId: scriptProp?.id || sv.asset,
                  });
                }
              }
            }

            if (boundHeroProps.length > 0) {
              const normalizeForMatch = (str: string) => {
                return str.toLowerCase()
                  .replace(/'s\b/g, 's')        // "leo's" -> "leos"
                  .replace(/['’]/g, '')          // remove remaining apostrophes
                  .replace(/[^a-z0-9\s]/g, ' ')   // replace other special chars with spaces
                  .replace(/\s+/g, ' ')          // collapse spaces
                  .trim();
              };

              for (const bindingShot of binding.shots) {
                if (!bindingShot.camera.startsWith('CAM_insert_hero_')) continue;

                // Find the scene shot to read its visual_details
                const sceneShot = scene.shots.find(s => s.shot_id === bindingShot.shot_id);
                if (!sceneShot) continue;

                const details = sceneShot.visual_details.toLowerCase();
                const cleanDetails = normalizeForMatch(sceneShot.visual_details);
                const subject = (sceneShot.blocking_anchor || sceneShot.subject || '').toLowerCase();
                const cleanSubject = normalizeForMatch(subject);

                // Score each bound prop by whether it's mentioned in the shot
                let bestMatch: { slotId: string; propId: string } | null = null;
                let bestScore = 0;

                for (const hp of boundHeroProps) {
                  let score = 0;
                  const cleanPropId = normalizeForMatch(hp.propId);
                  const cleanAsset = normalizeForMatch(hp.asset);

                  // 1. Absolute highest priority: direct match on shot subject/blocking_anchor
                  if (cleanSubject && (cleanSubject === cleanPropId || cleanSubject === cleanAsset)) {
                    score += 50;
                  }

                  // 2. High-priority full/exact matches in visual details
                  if (cleanDetails.includes(cleanPropId)) score += 10;
                  if (cleanDetails.includes(cleanAsset)) score += 10;

                  // 3. Keyword-based matching
                  const words = new Set<string>();
                  const splitWords = [
                    ...hp.propId.toLowerCase().split(/[_\-\s]+/),
                    ...hp.asset.toLowerCase().split(/[_\-\s]+/)
                  ];

                  // Ignore generic/stop words to prevent false matching
                  const ignoreWords = ['plain', 'letter', 'the', 'and', 'with', 'for', 'this', 'that', 'from'];

                  for (const word of splitWords) {
                    const cleanedWord = word.replace(/['’]/g, '');
                    if (cleanedWord.length > 2 && !ignoreWords.includes(cleanedWord)) {
                      words.add(cleanedWord);
                    }
                  }

                  for (const word of words) {
                    if (cleanDetails.includes(word)) {
                      score += 2;
                    }
                  }

                  if (score > bestScore) {
                    bestScore = score;
                    bestMatch = { slotId: hp.slotId, propId: hp.propId };
                  }
                }

                if (bestMatch && bestScore > 0) {
                  // Extract the slot number (HERO_PROP_1 -> 1) to build the camera name
                  const slotNum = bestMatch.slotId.replace('HERO_PROP_', '');
                  const correctCamera = `CAM_insert_hero_${slotNum}`;
                  if (bindingShot.camera !== correctCamera) {
                    console.log(`  🔧 [insert-fixup] ${bindingShot.shot_id}: ${bindingShot.camera} -> ${correctCamera} (prop: ${bestMatch.propId}, score: ${bestScore})`);
                    bindingShot.camera = correctCamera;
                  }
                }
              }
            }
            // ----- Deterministic COURTROOM camera fixup -----
            if (binding.archetype_id === 'courtroom_witness_stand' || binding.archetype_id === 'courtroom_main') {
              const lawyerSlotVal = binding.slots['ACTOR_LAWYER'] as { character_id?: string } | undefined;
              const isSwapped = lawyerSlotVal?.character_id?.toUpperCase().includes('PENDLETON') || false;
              const prosSlot = isSwapped ? 'ACTOR_LAWYER' : 'ACTOR_OPPOSING_COUNSEL';
              const defSlot = isSwapped ? 'ACTOR_OPPOSING_COUNSEL' : 'ACTOR_LAWYER';

              for (const bindingShot of binding.shots) {
                // Find the scene shot to read its details & dialogue
                const sceneShot = scene.shots.find(s => s.shot_id === bindingShot.shot_id);
                if (!sceneShot) continue;

                // Determine who is speaking or is the primary subject in this shot
                const speaker = sceneShot.dialogue?.speaker_id || sceneShot.blocking_anchor || sceneShot.subject;
                if (!speaker) continue;

                // Find the slot bound to this character using normalized word matching
                let speakerSlot: string | null = null;
                const titles = new Set(['DR', 'JUDGE', 'MR', 'MRS', 'MS', 'DOCTOR', 'HONORABLE']);
                const normWords = (s: string) => s.toUpperCase()
                  .replace(/[^A-Z0-9]/g, ' ')
                  .split(/\s+/)
                  .filter(w => w.length > 0 && !titles.has(w));

                const speakerWords = normWords(speaker);

                for (const [slotId, slotVal] of Object.entries(binding.slots)) {
                  const sv = slotVal as { character_id?: string };
                  const charId = sv.character_id;
                  if (charId) {
                    const slotWords = normWords(charId);
                    let matches = false;
                    if (slotWords.length > 0 && speakerWords.length > 0) {
                      if (slotWords.length > 1 && speakerWords.length > 1) {
                        matches = slotWords[0] === speakerWords[0];
                      } else if (slotWords.length === 1) {
                        matches = speakerWords.includes(slotWords[0]);
                      } else if (speakerWords.length === 1) {
                        matches = slotWords.includes(speakerWords[0]);
                      }
                    }
                    if (matches) {
                      speakerSlot = slotId;
                      break;
                    }
                  }
                }

                if (speakerSlot === prosSlot) {
                  // Ensure camera targets the Prosecutor
                  if (bindingShot.camera === 'CAM_lawyer_single') {
                    console.log(`  🔧 [courtroom-fixup] ${bindingShot.shot_id}: ${bindingShot.camera} -> CAM_prosecutor_standing_mcu (speaker: ${speaker} [Prosecutor])`);
                    bindingShot.camera = 'CAM_prosecutor_standing_mcu';
                  } else if (bindingShot.camera === 'CAM_lawyer_cu') {
                    console.log(`  🔧 [courtroom-fixup] ${bindingShot.shot_id}: ${bindingShot.camera} -> CAM_prosecutor_standing_cu (speaker: ${speaker} [Prosecutor])`);
                    bindingShot.camera = 'CAM_prosecutor_standing_cu';
                  } else if (bindingShot.camera === 'CAM_defense_desk_mcu') {
                    console.log(`  🔧 [courtroom-fixup] ${bindingShot.shot_id}: ${bindingShot.camera} -> CAM_prosecutor_desk_mcu (speaker: ${speaker} [Prosecutor])`);
                    bindingShot.camera = 'CAM_prosecutor_desk_mcu';
                  } else if (bindingShot.camera === 'CAM_defense_desk_cu') {
                    console.log(`  🔧 [courtroom-fixup] ${bindingShot.shot_id}: ${bindingShot.camera} -> CAM_prosecutor_desk_cu (speaker: ${speaker} [Prosecutor])`);
                    bindingShot.camera = 'CAM_prosecutor_desk_cu';
                  } else if (bindingShot.camera === 'CAM_ots_lawyer_to_witness') {
                    console.log(`  🔧 [courtroom-fixup] ${bindingShot.shot_id}: ${bindingShot.camera} -> CAM_ots_witness_to_lawyer (speaker: ${speaker} [Prosecutor])`);
                    bindingShot.camera = 'CAM_ots_witness_to_lawyer';
                  }
                } else if (speakerSlot === defSlot) {
                  // Ensure camera targets the Defense Lawyer
                  if (bindingShot.camera === 'CAM_prosecutor_standing_mcu') {
                    console.log(`  🔧 [courtroom-fixup] ${bindingShot.shot_id}: ${bindingShot.camera} -> CAM_lawyer_single (speaker: ${speaker} [Defense Lawyer])`);
                    bindingShot.camera = 'CAM_lawyer_single';
                  } else if (bindingShot.camera === 'CAM_prosecutor_standing_cu') {
                    console.log(`  🔧 [courtroom-fixup] ${bindingShot.shot_id}: ${bindingShot.camera} -> CAM_lawyer_cu (speaker: ${speaker} [Defense Lawyer])`);
                    bindingShot.camera = 'CAM_lawyer_cu';
                  } else if (bindingShot.camera === 'CAM_prosecutor_desk_mcu') {
                    console.log(`  🔧 [courtroom-fixup] ${bindingShot.shot_id}: ${bindingShot.camera} -> CAM_defense_desk_mcu (speaker: ${speaker} [Defense Lawyer])`);
                    bindingShot.camera = 'CAM_defense_desk_mcu';
                  } else if (bindingShot.camera === 'CAM_prosecutor_desk_cu') {
                    console.log(`  🔧 [courtroom-fixup] ${bindingShot.shot_id}: ${bindingShot.camera} -> CAM_defense_desk_cu (speaker: ${speaker} [Defense Lawyer])`);
                    bindingShot.camera = 'CAM_defense_desk_cu';
                  } else if (bindingShot.camera === 'CAM_ots_lawyer_to_witness') {
                    console.log(`  🔧 [courtroom-fixup] ${bindingShot.shot_id}: ${bindingShot.camera} -> CAM_ots_witness_to_lawyer (speaker: ${speaker} [Defense Lawyer])`);
                    bindingShot.camera = 'CAM_ots_witness_to_lawyer';
                  }
                } else if (speakerSlot === 'ACTOR_WITNESS') {
                  // Ensure camera targets the Witness
                  if (bindingShot.camera === 'CAM_ots_witness_to_lawyer') {
                    console.log(`  🔧 [courtroom-fixup] ${bindingShot.shot_id}: ${bindingShot.camera} -> CAM_ots_lawyer_to_witness (speaker: ${speaker} [Witness])`);
                    bindingShot.camera = 'CAM_ots_lawyer_to_witness';
                  }
                }
              }
            }

            // ----- Deterministic SPEAKER-VISIBILITY camera & subject fixup for ALL archetypes -----
            const templateDefForFixup = catalog.getTemplate(binding.archetype_id);
            const validCameraNames = new Set(
              (templateDefForFixup?.cameras ?? []).map((c: { name: string }) => c.name.toLowerCase())
            );

            for (const bindingShot of binding.shots) {
              const sceneShot = scene.shots.find(s => s.shot_id === bindingShot.shot_id);
              if (!sceneShot || !sceneShot.dialogue?.speaker_id) continue;

              const speaker = sceneShot.dialogue.speaker_id;

              // Find speaker slot in binding.slots
              let speakerSlot: string | null = null;
              const titles = new Set(['DR', 'JUDGE', 'MR', 'MRS', 'MS', 'DOCTOR', 'HONORABLE']);
              const normWords = (s: string) => s.toUpperCase()
                .replace(/[^A-Z0-9]/g, ' ')
                .split(/\s+/)
                .filter(w => w.length > 0 && !titles.has(w));
              const speakerWords = normWords(speaker);

              for (const [slotId, slotVal] of Object.entries(binding.slots)) {
                const charId = (slotVal as { character_id?: string })?.character_id;
                if (charId) {
                  const slotWords = normWords(charId);
                  let matches = false;
                  if (slotWords.length > 0 && speakerWords.length > 0) {
                    if (slotWords.length > 1 && speakerWords.length > 1) {
                      matches = slotWords[0] === speakerWords[0];
                    } else if (slotWords.length === 1) {
                      matches = speakerWords.includes(slotWords[0]);
                    } else if (speakerWords.length === 1) {
                      matches = slotWords.includes(speakerWords[0]);
                    }
                  }
                  if (matches) {
                    speakerSlot = slotId;
                    break;
                  }
                }
              }

              if (!speakerSlot) continue;

              // Ensure shot.subject matches speaker if speaker is an actor
              if (bindingShot.subject !== speaker) {
                console.log(`  🔧 [speaker-visibility-fixup] ${bindingShot.shot_id}: subject '${bindingShot.subject}' -> '${speaker}' (speaking character)`);
                bindingShot.subject = speaker;
              }

              const slotLetter = speakerSlot.replace('ACTOR_', '').toLowerCase();
              const currentCam = bindingShot.camera;

              // Fix camera mismatches where camera targets a different actor
              const otherSlotCamMatch = currentCam.match(/^CAM_(mcu|cu|ots)_([a-c])(_(clean|dirty|over_[a-c]))?$/i);
              if (otherSlotCamMatch) {
                const camType = otherSlotCamMatch[1].toLowerCase();
                const camTargetLetter = otherSlotCamMatch[2].toLowerCase();

                if (camTargetLetter !== slotLetter) {
                  let newCam = currentCam;
                  if (camType === 'mcu') {
                    const suffix = currentCam.endsWith('_dirty') ? '_dirty' : '_clean';
                    newCam = `CAM_mcu_${slotLetter}${suffix}`;
                  } else if (camType === 'cu') {
                    const suffix = currentCam.endsWith('_dirty') ? '_dirty' : '_clean';
                    newCam = `CAM_cu_${slotLetter}${suffix}`;
                  } else if (camType === 'ots') {
                    newCam = `CAM_ots_${slotLetter}_over_${camTargetLetter}`;
                  }

                  if (newCam !== currentCam) {
                    // Validate the target camera exists in the archetype template
                    if (validCameraNames.has(newCam.toLowerCase())) {
                      console.log(`  🔧 [speaker-visibility-fixup] ${bindingShot.shot_id}: ${currentCam} -> ${newCam} (speaker: ${speaker} [${speakerSlot}])`);
                      bindingShot.camera = newCam;
                    } else {
                      console.log(`  ⚠️ [speaker-visibility-fixup] ${bindingShot.shot_id}: wanted ${newCam} for speaker ${speaker} [${speakerSlot}], but camera does not exist in archetype. Keeping ${currentCam}.`);
                    }
                  }
                }
              } else if ((currentCam === 'CAM_2shot' || currentCam === 'CAM_master') && ['MCU', 'CU', 'MS', 'MWS'].includes(bindingShot.shot_type)) {
                // If camera is 2-shot / master but shot_type specifies medium/close framing, switch to speaker's MCU camera
                const targetMcu = `CAM_mcu_${slotLetter}_clean`;
                // Validate the target camera exists in the archetype template
                if (validCameraNames.has(targetMcu.toLowerCase())) {
                  console.log(`  🔧 [speaker-visibility-fixup] ${bindingShot.shot_id}: ${currentCam} -> ${targetMcu} (speaker: ${speaker} [${speakerSlot}], shot_type: ${bindingShot.shot_type})`);
                  bindingShot.camera = targetMcu;
                } else {
                  console.log(`  ⚠️ [speaker-visibility-fixup] ${bindingShot.shot_id}: wanted ${targetMcu} for speaker ${speaker} [${speakerSlot}], but camera does not exist in archetype. Keeping ${currentCam}.`);
                }
              }
            }

            // ----- Map beats and shot blocking/posture overrides to binding.json -----
            if (scene.relational_blocking?.beats) {
              (binding as any).beats = scene.relational_blocking.beats;
            }

            if (scene.relational_blocking?.shots) {
              for (const bindingShot of binding.shots) {
                const relShot = scene.relational_blocking.shots.find((s: any) => s.shot_id === bindingShot.shot_id);
                if (!relShot) continue;

                // 1. If beat is present on the shot, map it and skip shot_blocking
                if (relShot.beat) {
                  (bindingShot as any).beat = relShot.beat;
                  if (relShot.end_beat) {
                    (bindingShot as any).end_beat = relShot.end_beat;
                  }
                  (bindingShot as any).subject = relShot.subject;
                  (bindingShot as any).shot_type = relShot.shot_type;
                  (bindingShot as any).angle = relShot.angle;
                  (bindingShot as any).height = relShot.height;
                  continue;
                }

                // 2. Forward director metadata for dynamic camera generation
                (bindingShot as any).subject = relShot.subject;
                (bindingShot as any).shot_type = relShot.shot_type;
                (bindingShot as any).angle = relShot.angle;
                (bindingShot as any).height = relShot.height;
                if (relShot.end_beat) {
                  (bindingShot as any).end_beat = relShot.end_beat;
                }

                // 3. Fall back to legacy shot_blocking overrides
                if (relShot.actors && Array.isArray(relShot.actors)) {
                  const shotBlocking: any[] = [];
                  for (const actorOverride of relShot.actors) {
                    // Find slot ID (e.g. ACTOR_LAWYER) matching this character's ID (e.g. SARAH)
                    let matchedSlotId: string | null = null;
                    for (const [slotId, slotVal] of Object.entries(binding.slots)) {
                      if (slotId.startsWith('ACTOR_')) {
                        const sv = slotVal as { character_id?: string };
                        const charId = sv.character_id;
                        if (charId) {
                          const titles = new Set(['DR', 'JUDGE', 'MR', 'MRS', 'MS', 'DOCTOR', 'HONORABLE']);
                          const normWords = (s: string) => s.toUpperCase()
                            .replace(/[^A-Z0-9]/g, ' ')
                            .split(/\s+/)
                            .filter(w => w.length > 0 && !titles.has(w));

                          const wordsSlot = normWords(charId);
                          const wordsOverride = normWords(actorOverride.id);

                          let matches = false;
                          if (wordsSlot.length > 0 && wordsOverride.length > 0) {
                            if (wordsSlot.length > 1 && wordsOverride.length > 1) {
                              matches = wordsSlot[0] === wordsOverride[0];
                            } else if (wordsSlot.length === 1) {
                              matches = wordsOverride.includes(wordsSlot[0]);
                            } else if (wordsOverride.length === 1) {
                              matches = wordsSlot.includes(wordsOverride[0]);
                            }
                          }

                          if (matches) {
                            matchedSlotId = slotId;
                            break;
                          }
                        }
                      }
                    }

                    if (matchedSlotId) {
                      shotBlocking.push({
                        id: matchedSlotId,
                        posture: actorOverride.posture,
                        anchor: actorOverride.anchor,
                        seated_on: actorOverride.seated_on,
                        table: actorOverride.table,
                        face: actorOverride.face,
                        gaze: actorOverride.gaze,
                        visible: actorOverride.visible,
                      });
                    }
                  }
                  if (shotBlocking.length > 0) {
                    (bindingShot as any).shot_blocking = shotBlocking;
                    console.log(`  📌 [shot-blocking-override] Shot ${bindingShot.shot_id} got ${shotBlocking.length} override(s)`);
                  }
                }
              }
            }

            // Fallback: derive director metadata from scene.shots when
            // relational_blocking.shots is null/missing (LLM sometimes
            // omits the RB shots array). scene.shots[].camera always has
            // shot_type and angle from the content parser / director.
            for (const bindingShot of binding.shots) {
              const sceneShot = scene.shots.find(s => s.shot_id === bindingShot.shot_id);
              if (sceneShot) {
                (bindingShot as any).visual_details = sceneShot.visual_details;
              }
              if ((bindingShot as any).shot_type) continue; // already set from RB
              if (!sceneShot?.camera) continue;
              (bindingShot as any).shot_type = sceneShot.camera.shot_type;
              (bindingShot as any).angle = sceneShot.camera.angle;
              (bindingShot as any).subject = sceneShot.blocking_anchor || sceneShot.subject || '';
              // Forward beat reference from directed shot
              if ((sceneShot as any).beat && !(bindingShot as any).beat) {
                (bindingShot as any).beat = (sceneShot as any).beat;
              }
              if ((sceneShot as any).end_beat && !(bindingShot as any).end_beat) {
                (bindingShot as any).end_beat = (sceneShot as any).end_beat;
              }
            }

            // Coerce OTS cameras in binding to clean close-ups for micro-drama
            if (options?.videoType === VideoType.MICRO_DRAMA) {
              const templateDef = catalog.getTemplate(binding.archetype_id);
              if (templateDef && templateDef.cameras) {
                for (const bindingShot of binding.shots) {
                  if (bindingShot.camera && bindingShot.camera.toLowerCase().includes('ots')) {
                    const originalCam = bindingShot.camera;
                    const cleanCam = this.getCleanCameraForOTS(originalCam, templateDef.cameras);
                    if (cleanCam !== originalCam) {
                      console.log(`  🔄 [micro-drama-camera-coercion] Shot ${bindingShot.shot_id}: ${originalCam} -> ${cleanCam}`);
                      bindingShot.camera = cleanCam;
                    }
                  }
                }
              }
            }

            // Re-apply human camera overrides if any
            try {
              const overridesPath = path.join(movieDir, 'governance', 'camera_overrides.json');
              const exists = await fs.access(overridesPath).then(() => true).catch(() => false);
              if (exists) {
                const rawOverrides = await fs.readFile(overridesPath, 'utf8');
                const overridesData = JSON.parse(rawOverrides);
                if (overridesData && Array.isArray(overridesData.overrides)) {
                  for (const over of overridesData.overrides) {
                    if (over.scene_id === scene.scene_id) {
                      const bShot = binding.shots.find((s: any) => s.shot_id === over.shot_id);
                      if (bShot) {
                        console.log(`  🧑 [human-override-restore] Re-applying camera override for ${over.shot_id}: ${bShot.camera} -> ${over.override_camera}`);
                        bShot.camera = over.override_camera;
                        bShot.is_manual_override = true;
                      }
                    }
                  }
                }
              }
            } catch (e) {
              console.warn(`  ⚠️ Failed to restore camera overrides: ${(e as Error).message}`);
            }

            // ----- General camera validation: catch ALL invalid cameras before writing binding -----
            {
              const templateDefForValidation = catalog.getTemplate(binding.archetype_id);
              const validCams = new Set(
                (templateDefForValidation?.cameras ?? []).map((c: { name: string }) => c.name)
              );
              const validCamsLower = new Set(
                (templateDefForValidation?.cameras ?? []).map((c: { name: string }) => c.name.toLowerCase())
              );

              if (validCams.size > 0) {
                for (const bindingShot of binding.shots) {
                  if (bindingShot.is_manual_override) continue; // don't touch human overrides
                  const cam = bindingShot.camera;
                  if (!cam || validCamsLower.has(cam.toLowerCase())) continue;

                  // Camera doesn't exist — find the best fallback
                  // Try same type/suffix but with a different actor letter
                  const slotMatch = cam.match(/^(CAM_(?:mcu|cu|ots)_)[a-z](_.+)?$/i);
                  let fallback: string | null = null;
                  if (slotMatch) {
                    const prefix = slotMatch[1]; // e.g., "CAM_mcu_"
                    const suffix = slotMatch[2] || ''; // e.g., "_dirty"
                    // Try letters a, b in order (most common actor slots)
                    for (const letter of ['a', 'b']) {
                      const candidate = `${prefix}${letter}${suffix}`;
                      if (validCamsLower.has(candidate.toLowerCase())) {
                        // Find exact-cased name from template
                        fallback = [...validCams].find(v => v.toLowerCase() === candidate.toLowerCase()) || candidate;
                        break;
                      }
                    }
                  }

                  if (!fallback) {
                    // Last resort: use CAM_2shot if available, else CAM_master
                    fallback = validCamsLower.has('cam_2shot') ? 'CAM_2shot' : 'CAM_master';
                  }

                  console.log(`  ⚠️ [camera-validation] ${bindingShot.shot_id}: camera '${cam}' does not exist in archetype '${binding.archetype_id}'. Falling back to '${fallback}'.`);
                  bindingShot.camera = fallback;
                }
              }
            }

            const bindingPath = path.join(outDir, 'binding.json');
            await fs.writeFile(bindingPath, JSON.stringify(binding, null, 2));

            if (options?.blockingMode === 'shot-per-file') {
              const blenderPath = process.env.BLENDER_PATH || '/usr/bin/blender';
              const shotBuilderScript = path.resolve('blender/shot_scene_builder.py');
              const propsLib = path.resolve('blender/props_library.blend');
              const setCatalogPath = path.resolve('blender/standing_sets_catalog.json');

              let cmd = `"${blenderPath}" --background --python "${shotBuilderScript}" -- --binding "${bindingPath}" --out-dir "${outDir}" --props-library "${propsLib}"`;
              if (options?.renderEngine) {
                cmd += ` --render-engine "${options.renderEngine}"`;
              }
              if (options?.videoType) {
                cmd += ` --video-type "${options.videoType}"`;
              }
              if (setMatch) {
                cmd += ` --standing-set "${setMatch.set_id}" --standing-set-catalog "${setCatalogPath}"`;
              }
              if (options?.forceRender) {
                cmd += ' --force-render';
              }
              if (!shouldRender) {
                cmd += ' --skip-render';
              }
              console.log(`  🎬 [shot-per-file] Building base scene and deriving isolated shot files for ${scene.scene_id}...`);
              const { stdout, stderr } = await execAsync(cmd);
              if (stdout) console.log(stdout);
              if (stderr) console.error(stderr);
              useArchetype = true;
            } else if (options?.blockingMode === 'manual-3d' || options?.blockingMode === 'manual') {
              const blenderPath = process.env.BLENDER_PATH || '/usr/bin/blender';
              const builderScript = path.resolve('blender/previs_scene_builder.py');
              const exporterScript = path.resolve('blender/previs_exporter.py');
              const propsLib = path.resolve('blender/props_library.blend');
              const setCatalogPath = path.resolve('blender/standing_sets_catalog.json');

              let buildCmd = `"${blenderPath}" --background --python "${builderScript}" -- --binding "${bindingPath}" --out-dir "${outDir}" --props-library "${propsLib}"`;
              if (setMatch) {
                buildCmd += ` --standing-set "${setMatch.set_id}" --standing-set-catalog "${setCatalogPath}"`;
              }
              console.log(`  🎬 [previs-builder] Setting up previs scene for ${scene.scene_id}...`);
              const { stdout: bOut, stderr: bErr } = await execAsync(buildCmd);
              if (bOut) console.log(bOut);
              if (bErr) console.error(bErr);

              if (shouldRender) {
                const manifestPath = path.join(outDir, 'previs_manifest.json');
                let exportCmd = `"${blenderPath}" --background --python "${exporterScript}" -- --manifest "${manifestPath}" --binding "${bindingPath}" --out-dir "${outDir}"`;
                if (options?.forceRender) {
                  exportCmd += ' --force-render';
                }
                console.log(`  📸 [previs-exporter] Rendering previs frames for ${scene.scene_id}...`);
                const { stdout: eOut, stderr: eErr } = await execAsync(exportCmd);
                if (eOut) console.log(eOut);
                if (eErr) console.error(eErr);
              } else {
                console.log(`  ⏹  [previs-builder] Wrote previs_scene.blend and previs_manifest.json for scene ${scene.scene_id}. Skipping render.`);
              }
              useArchetype = true;
            } else if (!shouldRender) {
              console.log(`  ⏹  [block-only] Wrote binding.json for scene ${scene.scene_id}. Skipping Blender render.`);
              useArchetype = true;
            } else {
              const blenderPath = process.env.BLENDER_PATH || '/usr/bin/blender';
              const rendererScript = path.resolve('blender/render_scene.py');
              const propsLib = path.resolve('blender/props_library.blend');
              const setCatalogPath = path.resolve('blender/standing_sets_catalog.json');

              let cmd = `"${blenderPath}" --background --python "${rendererScript}" -- --binding "${bindingPath}" --out-dir "${outDir}" --props-library "${propsLib}"`;
              if (runCtx) {
                cmd += ` --run-id "${runCtx.runId}" --governance-dir "${runCtx.governanceDir}"`;
              }
              if (options?.renderEngine) {
                cmd += ` --render-engine "${options.renderEngine}"`;
              }
              if (options?.videoType) {
                cmd += ` --video-type "${options.videoType}"`;
              }
              if (setMatch) {
                cmd += ` --standing-set "${setMatch.set_id}" --standing-set-catalog "${setCatalogPath}"`;
              }
              if (options?.forceRender) {
                cmd += ' --force-render';
              }
              console.log(`  🎬 [archetype] Rendering scene ${scene.scene_id}...`);
              const { stdout, stderr } = await execAsync(cmd);
              if (stdout) console.log(stdout);
              if (stderr) console.error(stderr);
              useArchetype = true;
            }
          } else {
            console.warn(`  ⚠️ [archetype] Low confidence (${binding.confidence}) for scene ${scene.scene_id}. Falling back to legacy generator.`);
          }
        } catch (error: any) {
          console.error(`  ❌ [archetype] Matching failed for scene ${scene.scene_id}: ${error.message}. Falling back to legacy generator.`);
        }

        if (!useArchetype) {
          if (!shouldRender) {
            console.log(`  ⏹  [block-only] Skipping legacy Blender compile for ${scene.scene_id}.`);
          } else if (!scene.scene_bible && !scene.relational_blocking) {
            console.warn(`  ⚠️ [legacy] Skipping 3D compilation fallback for scene ${scene.scene_id} as it lacks scene_bible and relational_blocking.`);
          } else {
            // Legacy Fallback Path
            let attempts = 0;
            const maxAttempts = 4;
            let stagingFeedback: string | null = null;

            while (attempts < maxAttempts) {
              attempts++;
              if (stagingFeedback) {
                console.log(`  🔄 [staging] Retrying scene breakdown for ${scene.scene_id} (Attempt ${attempts})...`);
                const refined = await this.parser.refineSequence(sequence, metadata, `GEOMETRIC STAGING ERRORS: ${stagingFeedback}`);
                const refinedScene = refined.scenes.find(s => s.scene_id === scene.scene_id);
                if (refinedScene) {
                  Object.assign(scene, refinedScene);
                }
              }

              const spec = json2spec(sequence, scene.scene_id);
              const specPath = path.join(outDir, 'spec.json');
              await fs.mkdir(path.dirname(specPath), { recursive: true });
              await fs.writeFile(specPath, JSON.stringify(spec, null, 2));

              const blenderPath = process.env.BLENDER_PATH || '/usr/bin/blender';
              const compilerScript = path.resolve('src/pipelines/blender3d/compiler/build_scene.py');

              const cmd = `"${blenderPath}" --background --python "${compilerScript}" -- --spec "${specPath}" --out-dir "${outDir}"`;
              console.log(`  🎬 [legacy] Compiling scene ${scene.scene_id} (Attempt ${attempts})...`);
              try {
                const { stdout, stderr } = await execAsync(cmd);
                if (stdout) {
                  console.log(stdout);
                  const lines = stdout.split('\n');
                  const errors = lines.filter(l => l.includes('CRITICAL:') || l.includes('WARNING:'));
                  if (errors.length > 0) {
                    stagingFeedback = errors.join('; ');
                    console.warn(`  ❌ Staging validation failed: ${stagingFeedback}`);
                  } else {
                    stagingFeedback = null;
                  }
                }
                if (stderr) console.error(stderr);
              } catch (e: any) {
                console.error(`  ❌ Blender compilation failed for ${scene.scene_id}: ${e.message}`);
              }

              if (!stagingFeedback) break;
            }
          }
        }

        // Convert EXR/Depth if needed (Legacy compiler produces beauty.png/depth.png)
        // Archetype renderer already produces beauty.png/depth.png in shots/shot_id/
        // Stylist expects them in blocking_3d/<scene_id>/shots/<shot_id>/

        // No conversion needed for beauty.png as it's already PNG.

        // --- Greenlight Gate Checks (render phase) ---
        if (shouldRender && runCtx && useArchetype && (binding as any)) {
          const { GateEngine } = require('../governance/gate-engine');
          const engine = new GateEngine('.');

          // 1. Run Pre-Phase gates
          const preResults = await engine.runPrePhaseGates(sequence, scene.scene_id, binding, options);
          await this.checkGateEnforcement(runCtx, preResults, 'block', scene.scene_id);

          // 2. Run Post-Render gates with per-shot framing retry
          const MAX_FRAMING_RETRIES = 2;
          let anyRetried = false;

          for (const shot of scene.shots) {
            const shotDir = path.join(movieDir, 'blocking_3d', scene.scene_id, 'shots', shot.shot_id);
            let postResults = await engine.runPostPhaseGates('render', sequence, scene.scene_id, shot.shot_id, shotDir);

            // Check for subject_framing_quality failures that might be fixable by camera re-selection
            const framingFail = postResults.find(
              (r: any) => r.gate_id === 'subject_framing_quality' && r.status === 'fail'
            );

            if (framingFail) {
              const retryBindingPath = path.join(outDir, 'binding.json');
              let isManualOverride = false;
              try {
                if (await fs.access(retryBindingPath).then(() => true).catch(() => false)) {
                  const bindingData = JSON.parse(await fs.readFile(retryBindingPath, 'utf8'));
                  const bindingShot = bindingData.shots?.find((s: any) => s.shot_id === shot.shot_id);
                  if (bindingShot?.is_manual_override || bindingShot?.camera_override) {
                    isManualOverride = true;
                  }
                }
                const govOverridesPath = path.join(movieDir, 'governance', 'camera_overrides.json');
                if (await fs.access(govOverridesPath).then(() => true).catch(() => false)) {
                  const govData = JSON.parse(await fs.readFile(govOverridesPath, 'utf8'));
                  if (govData.overrides?.some((o: any) => o.scene_id === scene.scene_id && o.shot_id === shot.shot_id)) {
                    isManualOverride = true;
                  }
                }
              } catch { }

              if (isManualOverride) {
                console.log(`  👤 [framing-retry] Preserving manual human camera override for shot ${shot.shot_id}. Skipping automatic fallback retry.`);
              } else {
                let retryAttempt = 0;
                let resolved = false;

                while (retryAttempt < MAX_FRAMING_RETRIES && !resolved) {
                  retryAttempt++;
                  console.log(`  🔄 [framing-retry] Retrying shot ${shot.shot_id} (attempt ${retryAttempt}/${MAX_FRAMING_RETRIES})...`);

                  // Read the current metadata to check for camera_fallback info
                  const metaPath = path.join(shotDir, 'metadata.json');
                  let currentCam: string | null = null;
                  try {
                    const meta = JSON.parse(await fs.readFile(metaPath, 'utf8'));
                    currentCam = meta.camera;
                  } catch { /* proceed without camera info */ }

                  // Mutate the binding to try a different camera for this shot
                  const retryBindingPath = path.join(outDir, 'binding.json');
                  const bindingData = JSON.parse(await fs.readFile(retryBindingPath, 'utf8'));
                  const bindingShot = bindingData.shots?.find((s: any) => s.shot_id === shot.shot_id);
                  if (bindingShot && currentCam) {
                    // Mark the current camera as tried so render_scene's fallback skips it
                    bindingShot._tried_cameras = bindingShot._tried_cameras || [];
                    bindingShot._tried_cameras.push(currentCam);
                    // Clear the explicit camera assignment to let the matcher try again
                    delete bindingShot.camera;
                    await fs.writeFile(retryBindingPath, JSON.stringify(bindingData, null, 2));
                  }

                  // Re-render only this shot
                  const blenderPath = process.env.BLENDER_PATH || '/usr/bin/blender';
                  const rendererScript = path.resolve('blender/render_scene.py');
                  const propsLib = path.resolve('blender/props_library.blend');
                  const setCatalogPath = path.resolve('blender/standing_sets_catalog.json');

                  let retryCmd = `"${blenderPath}" --background --python "${rendererScript}" -- --binding "${retryBindingPath}" --out-dir "${outDir}" --props-library "${propsLib}" --shot "${shot.shot_id}" --force-render`;
                  if (options?.renderEngine) retryCmd += ` --render-engine "${options.renderEngine}"`;
                  if (options?.videoType) retryCmd += ` --video-type "${options.videoType}"`;
                  const standingSetId = (binding as any).standing_set_id;
                  if (standingSetId) retryCmd += ` --standing-set "${standingSetId}" --standing-set-catalog "${setCatalogPath}"`;
                  if (runCtx) retryCmd += ` --run-id "${runCtx.runId}" --governance-dir "${runCtx.governanceDir}"`;

                  try {
                    const { stdout, stderr } = await execAsync(retryCmd);
                    if (stdout) console.log(stdout);
                    if (stderr) console.error(stderr);
                  } catch (retryErr: any) {
                    console.error(`  ❌ [framing-retry] Re-render failed: ${retryErr.message}`);
                    break;
                  }

                  // Re-evaluate the gates
                  postResults = await engine.runPostPhaseGates('render', sequence, scene.scene_id, shot.shot_id, shotDir);
                  const stillFailing = postResults.find(
                    (r: any) => r.gate_id === 'subject_framing_quality' && r.status === 'fail'
                  );

                  if (!stillFailing) {
                    console.log(`  ✅ [framing-retry] Shot ${shot.shot_id} resolved after ${retryAttempt} retry(ies)`);
                    resolved = true;
                    anyRetried = true;
                  }
                }

                if (!resolved) {
                  console.warn(`  ⚠️ [framing-retry] Shot ${shot.shot_id} still failing after ${MAX_FRAMING_RETRIES} retries`);
                }
              }
            }

            await this.checkGateEnforcement(runCtx, postResults, 'render', scene.scene_id, shot.shot_id);
          }

          // 3. Run Scene-level Framing Gate
          const sceneShotsDir = path.join(movieDir, 'blocking_3d', scene.scene_id, 'shots');
          const sceneFramingResults = await engine.runSceneFramingGate(sequence, scene.scene_id, sceneShotsDir);
          await this.checkGateEnforcement(runCtx, sceneFramingResults, 'render', scene.scene_id);
        }
      }
    }

    try {
      this.characterSheetStyleBuffer = await fs.readFile('references/character_sheet_template.jpg');
    } catch {
      try {
        this.characterSheetStyleBuffer = await fs.readFile('references/simplified_character_sheet_template.jpg');
      } catch {
        console.warn('⚠️ Could not load character sheet style reference image.');
      }
    }


    // NOTE: Do NOT early-return when imageProvider is null.
    // Voice selection (in the character loop below) must run even in storyboard mode.
    // Image-dependent sections are individually guarded.

    // 1. Global Scene Blocking (Generate FIRST to anchor everything)
    // Blocking diagrams are disabled because we use Blender images for staging.
    if (false && !options?.noBlockingDiagrams) {
      for (const scene of sequence.scenes || []) {
        console.log(`  📐 Generating Blocking Map for Scene ${scene.scene_id}...`);
        let buffer: Buffer;

        if ((scene as any).blocking_data || scene.relational_blocking) {
          console.log(`    🎨 Using programmatic renderer for ${scene.scene_id}...`);
          const blockingSource = scene.relational_blocking || (scene as any).blocking_data;
          buffer = await this.blockingRenderer.render(blockingSource, undefined, scene, sequence.metadata.title);
        } else {
          console.warn(`    ⚠️ Missing ground truth spatial data for ${scene.scene_id}. Falling back to image generation...`);
          const blockingPrompt = `Overhead spatial reference guide for scene: ${scene.situational_setup}. 
            IMPORTANT: This is a global layout map for the entire scene. Focus on the spatial relationship between actors and props. 
            STRICT REQUIREMENT: DO NOT include any camera icons, FOV lines, or shot-specific annotations in this global map. 
            ${this.BLOCKING_STYLE}`;

          const blockingOptions: ImageProviderOptions = { aspectRatio: "1:1", allowText: true, imageSize: options?.resolution };
          if (this.blockingStyleBuffer) {
            blockingOptions.labeledImages = { blocking_style_reference: this.blockingStyleBuffer as Buffer };
          }

          buffer = await this.generateValidatedImage(blockingPrompt, blockingOptions);
        }

        if (this.vaultManager) {
          await this.vaultManager!.saveBlockingMap(scene.scene_id, buffer);
        }
        this.globalBlockingBuffers.set(scene.scene_id, buffer);
      }
    } else {
      console.log('📐 Skipping Scene Blocking Maps (--no-blocking-diagrams)');
    }

    // 2. Props
    for (const prop of sequence.props || []) {
      if (options?.blockingOnly || options?.storyboard || !shouldRender) {
        console.log(`  📦 Skipping Reference Image for Prop: ${prop.id} (${!shouldRender ? 'Block Phase Only' : options?.storyboard ? 'Storyboard' : 'Blocking'} Mode)`);
        continue;
      }
      if (prop.reference_path) {
        try {
          const buffer = await fs.readFile(prop.reference_path);
          this.propBuffers.set(prop.id, buffer);
          console.log(`  📦 Re-using existing Reference Image for Prop: ${prop.id}`);
          continue;
        } catch {
          // If reading failed (e.g. file doesn't exist), proceed to generate
        }
      }
      console.log(`  📦 Generating Reference Image for Prop: ${prop.id}...`);
      const propPrompt = `Create a professional, PHOTOREALISTIC cinematic reference image of a prop: ${prop.id}: ${prop.prompt}. 
        High detail, cinematic lighting, macro photography, isolated on a neutral studio background. 
        NO DRAWING, NO ANIMATION, NO CONCEPT ART, NO TEXT.`;

      const propOptions: ImageProviderOptions = { aspectRatio: "1:1", imageSize: options?.resolution || "1K" };
      const optimizedPropPrompt = await this.promptOptimizer.optimizeImagePrompt(
        propPrompt,
        (options as any)?.imageModel || ImageModel.NANO_BANANA_3,
        { aspectRatio: "1:1", resolution: options?.resolution || "1K" }
      );

      const buffer = await this.generateValidatedImage(optimizedPropPrompt, propOptions);
      prop.reference_path = await this.vaultManager.savePropAsset(prop.id, 'reference.png', buffer);
      this.propBuffers.set(prop.id, buffer);
    }

    // 3. Characters
    for (const char of sequence.characters || []) {
      const charDnaPath = path.join(movieDir, 'vault', 'characters', char.id, 'dna_sheet.png');
      try {
        const buffer = await fs.readFile(charDnaPath);
        this.characterBuffers.set(char.id, buffer);
        console.log(`  👥 Re-using existing DNA Sheet for ${char.id}`);
      } catch {
        if (this.imageProvider && !options?.blockingOnly && !options?.locationsOnly && !options?.storyboard && shouldRender) {
          console.log(`  👥 Generating DNA Sheet for ${char.id}...`);
          // Look up wardrobe from scene bible so the DNA sheet shows the correct outfit
          let wardrobeClause = '';
          for (const scene of sequence.scenes) {
            const castEntry = scene.scene_bible?.cast?.find(c => c.id === char.id);
            if (castEntry?.wardrobe) {
              wardrobeClause = ` They are wearing: ${this.resolveWardrobe(castEntry, char)}.`;
              break;
            }
          }
          const sanitizedDna = PromptSanitizer.sanitizeCharacterDna(char.dna_prompt);
          const characterSheetPrompt = `Create a technical 3-panel character turnaround reference sheet for an original, unique fictional character (${sanitizedDna}.${wardrobeClause}) on a solid, seamless neutral 18% grey studio cyclorama backdrop (16:9 ratio).

STRICT COMPOSITION: Arrange into exactly three distinct vertical panels side-by-side in a single 16:9 horizontal image:
1. Left Panel (Headless Front Wardrobe): A standing neck-down figure strictly from the base of the neck down to the shoes. CRITICAL MANDATORY REQUIREMENT: THIS LEFT FIGURE IS 100% HEADLESS. ZERO HEAD, ZERO FACE, ZERO HAIR ABOVE THE COLLAR. The neck is cleanly cut off at the collar line, displaying ONLY the shoulders, torso, arms resting relaxed at sides, legs, footwear, and the front clothing (${sanitizedDna}.${wardrobeClause}). DO NOT draw a head or face on the left panel.
2. Middle Panel (Back View): A standing back view of the character facing away from the camera, displaying the back of the head, hair styling, back collar, and full wardrobe from behind.
3. Right Panel (3/4 Close-Up Portrait): A large, highly detailed 3/4-view close-up photographic portrait of the character's head, face, and collar at eye level. Showcase crisp facial features, skin pores, and wet living eyes with pinpoint specular catch-lights. Calm, neutral resting expression with closed lips and neutral brow.

STRICT REQUIREMENT: Character must be a completely original, fictional person (no celebrities or public figures). Full natural color photography with authentic skin tones and realistic clothing colors (NO black and white, greyscale, or sepia). Solid neutral grey background with zero clutter, props, or furniture.
Lighting & Style: Uniform 5600K studio softbox illumination, balanced depth of field, edge-to-edge optical clarity, photorealistic DSLR. No text.`;

          const charOptions: ImageProviderOptions = { aspectRatio: "16:9", imageSize: options?.resolution || "1K", allowText: true };
          if (this.characterSheetStyleBuffer) {
            charOptions.labeledImages = { character_sheet_style: this.characterSheetStyleBuffer };
          }

          const optimizedCharPrompt = await this.promptOptimizer.optimizeImagePrompt(
            characterSheetPrompt,
            (options as any)?.imageModel || ImageModel.NANO_BANANA_3,
            { aspectRatio: "16:9", resolution: options?.resolution || "1K" }
          );

          const buffer = await this.generateValidatedImage(optimizedCharPrompt, charOptions);
          await this.vaultManager.saveCharacterAsset(char.id, 'dna_sheet.png', buffer);
          this.characterBuffers.set(char.id, buffer);
        }
      }

      let voiceExists = false;
      if (char.voice_ref_wav) {
        try {
          await fs.access(char.voice_ref_wav);
          voiceExists = true;
        } catch {
          voiceExists = false;
        }
      }

      const needsVoiceMapping = !char.voice_ref_wav || !voiceExists;
      if (needsVoiceMapping && !options?.locationsOnly) {
        console.log(`  🎙 Selecting best voice for ${char.id} based on DNA...`);
        try {
          const matchedVoicePath = await this.voiceSelector.selectVoice(char.id, char.dna_prompt);
          char.voice_ref_wav = matchedVoicePath;
          console.log(`    ✅ Selected voice for ${char.id}: ${char.voice_ref_wav}`);
        } catch (error) {
          console.warn(`    ⚠️ Failed to map voice for ${char.id}: ${error}`);
        }
      }
    }

    // 4. Locations
    for (const loc of sequence.locations || []) {
      if (options?.blockingOnly || options?.storyboard) {
        console.log(`  📍 Skipping Environmental Bible for ${loc.id} (${options?.storyboard ? 'Storyboard' : 'Blocking'} Mode)`);
        continue;
      }
      console.log(`  📍 Generating Environmental Bible for ${loc.id}...`);

      // Find the first scene that uses this location to use its blocking as a reference
      const scene = sequence.scenes.find(s => s.location_id === loc.id);
      const locLabeledImages: Record<string, Buffer> = {};

      // Add Prop Reference Images for consistency
      for (const prop of sequence.props || []) {
        const buf = this.propBuffers.get(prop.id);
        if (buf) {
          locLabeledImages[`PROP_${prop.id}`] = buf;
        }
      }

      // --- 4a. Location reference images are no longer generated in pre-production ---
      // They will be generated during the scene assembly phase instead.
    }

    await this.saveSequence(movieDir, sequence);
    console.log('✅ Phase 2 complete.');
  }

  async generateAudio(options?: { blockingOnly?: boolean, locationsOnly?: boolean }): Promise<void> {
    if (options?.blockingOnly || options?.locationsOnly) {
      console.log(`🎙 Skipping Global Audio (${options?.blockingOnly ? 'Blocking' : 'Location'} Mode)`);
      return;
    }
    console.log('🎙 Phase 3 (Global Audio) - Handled during Shot Generation.');
  }

  /**
   * Phase 4: Shot Generation
   */
  async generateShots(sequence: MovieSequence, options?: { imagesOnly?: boolean, blockingOnly?: boolean, locationsOnly?: boolean, noBlockingDiagrams?: boolean, contextual?: boolean, resolution?: string, storyboard?: boolean, mannequinEdit?: boolean, renderEngine?: string, skipAmbient?: boolean, blockingMode?: string, variations?: number, videoType?: VideoType, videoModel?: VideoModel, videoResolution?: string, videoUpscale?: number, videoUpscaler?: VideoUpscalerEngine }): Promise<void> {
    if (options?.locationsOnly) {
      console.log('🎥 Skipping Phase 4: Shot Generation (Location Mode)');
      return;
    }
    console.log(`🎥 Starting Phase 4: Shot Generation${options?.contextual ? ' (Contextual Mode)' : ''}...`);
    if (!this.vaultManager) {
      this.vaultManager = new VaultManager(this.outputBaseDir, sequence.movie_id);
      await this.vaultManager.initialize();
    }
    const movieDir = path.join(this.outputBaseDir, sequence.movie_id);
    const runCtx = this.getRunContext(movieDir, options);
    if (runCtx && options) {
      (options as any).runContext = runCtx;
    }

    // Load existing character DNA sheets and prop reference images if they aren't in memory
    for (const char of sequence.characters || []) {
      if (!this.characterBuffers.has(char.id)) {
        const charDnaPath = path.join(movieDir, 'vault', 'characters', char.id, 'dna_sheet.png');
        try {
          const buffer = await fs.readFile(charDnaPath);
          this.characterBuffers.set(char.id, buffer);
          console.log(`  👥 Loaded DNA Sheet for ${char.id} from vault`);
        } catch {
          // Ignore if it doesn't exist yet
        }
      }
    }
    for (const prop of sequence.props || []) {
      if (!this.propBuffers.has(prop.id) && prop.reference_path) {
        try {
          const buffer = await fs.readFile(prop.reference_path);
          this.propBuffers.set(prop.id, buffer);
          console.log(`  📦 Loaded Reference Image for Prop: ${prop.id} from ${prop.reference_path}`);
        } catch {
          // Ignore if it doesn't exist
        }
      }
    }

    // Sync dialogue from relational blocking to shots if missing
    for (const scene of sequence.scenes) {
      if (scene.relational_blocking?.shots) {
        for (const shot of scene.shots) {
          if (!shot.dialogue) {
            const relShot = scene.relational_blocking.shots.find((s: any) => s.shot_id === shot.shot_id);
            if (relShot?.dialogue) {
              shot.dialogue = relShot.dialogue;
            }
          }
        }
      }
    }

    // Ensure style references are loaded
    await this.loadShotTypeReferences();
    if (!this.blockingStyleBuffer) {
      try {
        this.blockingStyleBuffer = await fs.readFile('references/two_people_table_medium.png');
      } catch (error) {
        console.warn('⚠️ Could not load blocking style reference image.');
      }
    }

    for (const scene of sequence.scenes) {
      console.log(`🎬 Processing Scene: ${scene.scene_id}`);

      // Wait for Storyboard approval before proceeding to style/motion phases of this scene
      if (runCtx && (options?.storyboard || options?.blockingMode === '3d' || options?.blockingMode === 'shot-per-file')) {
        await this.waitForStoryboardApproval(scene, runCtx, options);
      }



      // --- NEW STEP: Style Background Anchors ---
      if (this.imageProvider && !options?.contextual && !options?.storyboard && !options?.mannequinEdit) {
        const bgAnchorsDir = path.join(movieDir, 'blocking_3d', scene.scene_id, 'bg_anchors');
        const manifestPath = path.join(bgAnchorsDir, 'bg_anchors.json');
        try {
          const fsSync = require('fs');
          if (fsSync.existsSync(manifestPath)) {
            const manifest = JSON.parse(fsSync.readFileSync(manifestPath, 'utf8'));
            if (manifest.views) {
              console.log(`  🖼  Styling Background Anchors for ${scene.scene_id}...`);
              const loc = sequence.locations?.find(l => l.id === scene.location_id);

              // Load features from the first shot's metadata
              let wallFeatures: any = {};
              let setDesc = loc?.location_prompt || scene.situational_setup;
              // For anchor prompts, use a short atmospheric description without
              // wall-by-wall spatial details. The full setDesc mentions all four
              // walls which confuses the AI when the camera only sees one.
              const anchorLocationDesc = loc?.location_prompt || scene.situational_setup;

              // Extract generic location description to prevent details bloom
              let genericLocationDesc = anchorLocationDesc;
              const featuringMatch = genericLocationDesc.match(/^(.*?)(?:,?\s+featuring\s+.*)$/i);
              if (featuringMatch) {
                genericLocationDesc = featuringMatch[1];
              }
              genericLocationDesc = genericLocationDesc.trim().replace(/[,.]$/, '');

              // Build [LIGHTING] from the scene_bible's structured lighting object
              // (matches the shot prompt format exactly)
              let lightingStr = '';
              if (scene.scene_bible?.lighting) {
                const lt = scene.scene_bible.lighting;
                lightingStr = `\n\n[LIGHTING] key: ${lt.key_direction}, ${lt.key_kelvin}K. fill: ${lt.fill_kelvin}K. contrast: ${lt.contrast_ratio}. palette: ${lt.palette}. film: ${lt.film_emulation}.`;
              }

              if (scene.shots.length > 0) {
                const shotMetaPath = path.join(movieDir, 'blocking_3d', scene.scene_id, 'shots', scene.shots[0].shot_id, 'metadata.json');
                if (fsSync.existsSync(shotMetaPath)) {
                  const shotMeta = JSON.parse(fsSync.readFileSync(shotMetaPath, 'utf8'));
                  wallFeatures = shotMeta.standing_set_wall_features || {};
                  if (shotMeta.standing_set_description) {
                    setDesc = `[STANDING SET] Location: "${shotMeta.standing_set_id}". ${shotMeta.standing_set_description}`;
                  }
                }
              }

              // Process 'establishing' first
              let establishedAnchorBuf: Buffer | null = null;
              if (manifest.views['establishing']) {
                const filename = manifest.views['establishing'];
                const vaultPath = path.join(this.vaultManager!.getVaultPath(), 'locations', scene.location_id, `anchor_${filename}`);
                if (!fsSync.existsSync(vaultPath)) {
                  console.log(`    🎨 Generating Styled Anchor: establishing...`);
                  const rawBuffer = await fs.readFile(path.join(bgAnchorsDir, filename as string));

                  // Only describe wall(s) the establishing camera actually sees.
                  // A 35mm lens has ~54° HFOV so the camera primarily sees the wall
                  // directly ahead. At corner angles, two walls may be visible.
                  // This mirrors the corner-detection logic in computeBackgroundDirection.
                  let estWallDesc = '';
                  const estFaces: string = manifest.establishing_faces || 'north';

                  // Clean up compass directions in visible background description
                  if (wallFeatures[estFaces]) {
                    const cleanedDesc = this.cleanWallFeatures(wallFeatures[estFaces]);
                    if (cleanedDesc) {
                      estWallDesc = `\n\n[VISIBLE BACKGROUND] The wall at the back/center of the frame features: ${cleanedDesc}.`;
                    }
                  }

                  const anchorPrompt = `[ATTACHED IMAGES]\nimage 1 - Camera reference image. Absolute ground truth for camera angle, perspective, composition, and object placement.\n\n[INSTRUCTIONS]\nCreate a high-fidelity 4K photorealistic canonical reference image of the full room in the location: ${genericLocationDesc}${estWallDesc}\n\n[SET_FIXED] ${scene.scene_bible?.loc_tag || ''}. This is a location reference shot showing the furnished room WITHOUT any people.${lightingStr}\n\n[CAMERA & PERSPECTIVE LOCK]\nThe camera reference image 1 is the absolute ground truth for the camera view. YOU MUST EXACTLY MATCH AND REPLICATE the camera angle, perspective, composition, and object placement shown in the camera reference image 1.\n\n[PROPS PLACEHOLDERS]\nThe blocky props (e.g. tables, chairs, etc) in the camera reference image 1 are just spatial placeholders. You must replace them with photorealistic, real props.\n\n[NO CHARACTERS]\nDO NOT INCLUDE ANY CHARACTERS OR PEOPLE IN THIS IMAGE. The room should contain furniture and props but NO people.\n\n- Quality: Cinematic lighting, high dynamic range, photorealistic. No Text.`;

                  establishedAnchorBuf = await this.generateValidatedImage(anchorPrompt, {
                    labeledImages: { 'camera reference': rawBuffer },
                    aspectRatio: options?.videoType === VideoType.MICRO_DRAMA ? "9:16" : "16:9",
                    imageSize: options?.resolution || "4K"
                  });
                  await this.vaultManager!.saveLocationAsset(scene.location_id, `anchor_${filename}`, establishedAnchorBuf);
                } else {
                  establishedAnchorBuf = await fs.readFile(vaultPath);
                }
              }

              // Process wall anchors
              for (const [viewKey, filename] of Object.entries(manifest.views)) {
                if (viewKey === 'establishing' || !this.vaultManager) continue;

                const vaultPath = path.join(this.vaultManager.getVaultPath(), 'locations', scene.location_id, `anchor_${filename}`);
                if (!fsSync.existsSync(vaultPath)) {
                  console.log(`    🎨 Generating Styled Anchor: ${viewKey}...`);
                  const rawBuffer = await fs.readFile(path.join(bgAnchorsDir, filename as string));

                  let wallSpecificDescription = '';
                  if (viewKey.startsWith('wall_')) {
                    const dir = viewKey.replace('wall_', '');
                    const directions = ['north', 'east', 'south', 'west'];
                    const facedIdx = directions.indexOf(dir);
                    if (facedIdx !== -1) {
                      const parts: string[] = [];

                      const centerRaw = wallFeatures[dir];
                      if (centerRaw) {
                        const cleaned = this.cleanWallFeatures(centerRaw);
                        if (cleaned) {
                          parts.push(`The wall at the back/center of the frame features: ${cleaned}.`);
                        }
                      }

                      const leftWall = directions[(facedIdx + 3) % 4];
                      const leftRaw = wallFeatures[leftWall];
                      if (leftRaw) {
                        const cleaned = this.cleanWallFeatures(leftRaw);
                        if (cleaned) {
                          parts.push(`The left side of the frame features: ${cleaned}.`);
                        }
                      }

                      const rightWall = directions[(facedIdx + 1) % 4];
                      const rightRaw = wallFeatures[rightWall];
                      if (rightRaw) {
                        const cleaned = this.cleanWallFeatures(rightRaw);
                        if (cleaned) {
                          parts.push(`The right side of the frame features: ${cleaned}.`);
                        }
                      }

                      if (parts.length > 0) {
                        wallSpecificDescription = `\n\n[VISIBLE BACKGROUND]\n${parts.join('\n')}`;
                      }
                    }
                  }

                  let attachedImagesStr = `image 1 - Camera reference image. Absolute ground truth for camera angle, perspective, composition, and object placement.`;
                  let estRefStr = '';
                  const labeledImagesForGen: any = { 'camera reference': rawBuffer };

                  if (establishedAnchorBuf) {
                    attachedImagesStr += `\nimage 2 - Master lighting and furnishing reference.`;
                    labeledImagesForGen['establishing reference'] = establishedAnchorBuf;
                    estRefStr = `\n\n[ESTABLISHING REFERENCE]\nimage 2 is the master reference for the room's lighting, mood, color palette, and furnishing style.\nThe wall paint, lighting temperature, and overall mood MUST match image 2. The furniture models, materials, and textures must exactly match the style shown in image 2 so that all images appear to belong to the exact same room at the exact same time of day.`;
                  }

                  const anchorPrompt = `[ATTACHED IMAGES]\n${attachedImagesStr}\n\n[INSTRUCTIONS]\nCreate a high-fidelity 4K photorealistic canonical reference image of a specific wall in the location: ${genericLocationDesc}${wallSpecificDescription}\n\n[SET_FIXED] ${scene.scene_bible?.loc_tag || ''}. This is a location reference shot showing the furnished room.${lightingStr}${estRefStr}\n\n[CAMERA & PERSPECTIVE LOCK]\nThe camera reference image 1 is the absolute ground truth for the camera view. YOU MUST EXACTLY MATCH AND REPLICATE the camera angle, perspective, composition, and object placement shown in the camera reference image 1.\n\n[PROPS PLACEHOLDERS]\nThe blocky props (e.g. tables, chairs, etc) in the camera reference image 1 are just spatial placeholders. You must replace them with photorealistic, real props.\n\n[BACKGROUND EXTRAS]\nThe mannequin silhouettes visible in the camera reference are anonymous background extras. Style them as photorealistic people in appropriate attire, maintaining their exact positions, poses, and scale from the reference. DO NOT add any new people beyond those shown as mannequins. DO NOT include any named or featured characters.\n\n- Quality: Cinematic lighting, high dynamic range, photorealistic. No Text.`;

                  const styledBuffer = await this.generateValidatedImage(anchorPrompt, {
                    labeledImages: labeledImagesForGen,
                    aspectRatio: options?.videoType === VideoType.MICRO_DRAMA ? "9:16" : "16:9",
                    imageSize: options?.resolution || "4K"
                  });

                  await this.vaultManager.saveLocationAsset(scene.location_id, `anchor_${filename}`, styledBuffer);
                }
              }
            }
          }
        } catch (e) {
          console.warn(`  ⚠️ Failed to style background anchors for ${scene.scene_id}:`, e);
        }
      }

      // Ensure blocking diagrams for the scene are generated first (if needed)
      // Blocking diagrams are disabled because we use Blender images for staging.
      if (false && !options?.noBlockingDiagrams && !options?.storyboard) {
        for (const shot of scene.shots) {
          if (!shot.blocking_diagram_path) {
            await this.generateShotBlocking(shot, scene, sequence, options);
          }
        }
      }

      const activePhases = (options as any)?.phases ? (options as any).phases.split(',') : ['block', 'render', 'style', 'motion'];
      const shouldStyle = activePhases.includes('style');
      const shouldMotion = activePhases.includes('motion');

      if (!shouldStyle && !shouldMotion) {
        console.log(`  ⏹  Stopping after blocking/render phases as requested.`);
        continue;
      }

      // --- 3D / Storyboard Mode Phase 3 & 4 ---
      if (options?.blockingMode === '3d' || options?.blockingMode === 'manual-3d' || options?.blockingMode === 'shot-per-file' || options?.storyboard) {
        if (!options?.storyboard && !this.stylist) {
          throw new Error('Stylist not initialized for 3D Mode');
        }

        console.log(`🎬 ${options?.storyboard ? 'Storyboard' : '3D'} Mode: Processing Scene ${scene.scene_id} (${scene.shots.length} shots)...`);
        for (const shot of scene.shots) {
          let buffer: Buffer;

          if (options?.storyboard) {
            // Storyboard Mode: Use the Blender render directly as the base frame
            const renderPath = path.join(movieDir, 'blocking_3d', scene.scene_id, 'shots', shot.shot_id, 'beauty.png');
            try {
              buffer = await fs.readFile(renderPath);
              console.log(`  🖼  Using Blender render for storyboard: ${shot.shot_id}`);
            } catch (error) {
              console.warn(`  ⚠️ Storyboard render not found for ${shot.shot_id}, skipping. (${renderPath})`);
              continue;
            }
          } else {
            // Standard 3D Mode: Style the shot using AI
            buffer = await this.stylist!.styleShot(shot, scene, sequence, {
              resolution: options?.resolution,
              upscale: (options as any)?.upscale,
              seed: (options as any)?.seed,
              variations: (options as any)?.variations,
              scorer: this.imageValidator,
              outputDir: path.join(this.outputBaseDir, sequence.movie_id, 'vault', 'shots', scene.scene_id, shot.shot_id, 'turns')
            });
          }

          // Handle ending frame generation for every shot
          let endFrameBuffer: Buffer | undefined;
          const renderEndPath = path.join(movieDir, 'blocking_3d', scene.scene_id, 'shots', shot.shot_id, 'beauty_end.png');
          if (options?.storyboard) {
            try {
              endFrameBuffer = await fs.readFile(renderEndPath);
              console.log(`  🖼  Using Blender render for storyboard ending frame: ${shot.shot_id}`);
            } catch (error) {
              // End frame render not available — not an error, just no end frame for this shot
            }
          } else {
            try {
              endFrameBuffer = await this.stylist!.styleShot(shot, scene, sequence, {
                resolution: options?.resolution,
                upscale: (options as any)?.upscale,
                seed: (options as any)?.seed,
                variations: (options as any)?.variations,
                scorer: this.imageValidator,
                outputDir: path.join(this.outputBaseDir, sequence.movie_id, 'vault', 'shots', scene.scene_id, shot.shot_id, 'turns'),
                isEndFrame: true
              });
            } catch (error) {
              // End frame styling not available — not an error
            }
          }

          if (endFrameBuffer) {
            const endFramePath = await this.vaultManager.saveShotAsset(scene.scene_id, shot.shot_id, 'end_frame.png', endFrameBuffer);
            shot.end_frame_path = endFramePath;
          }

          if (!options?.storyboard && shouldMotion && (options as any)?.shotPipeline === 'gemini-veo') {
            if (!this.motion) throw new Error('Motion provider not initialized for gemini-veo');
            const veoVideoPath = await this.motion.generateMotion(buffer, shot, scene, sequence, endFrameBuffer);
            shot.raw_video_path = path.resolve(veoVideoPath);
          }

          if (shouldMotion || shouldStyle || options?.storyboard) {
            await this.processShotMedia(shot, scene, sequence, buffer, options);
          }

          // --- Greenlight Gate Checks (style & motion phases) ---
          if (runCtx && !options?.storyboard) {
            const { GateEngine } = require('../governance/gate-engine');
            const engine = new GateEngine('.');
            const vaultShotDir = path.join(movieDir, 'vault', 'shots', scene.scene_id, shot.shot_id);

            if (shouldStyle) {
              const styleResults = await engine.runPostPhaseGates('style', sequence, scene.scene_id, shot.shot_id, vaultShotDir);
              const styleFailed = styleResults.some((r: any) => r.status === 'fail');

              if (styleFailed && options?.variations === 1 && this.stylist) {
                console.log(`⚠️ Style gate failed for ${shot.shot_id}. Auto-triggering 1 refinement turn with higher variations...`);
                const reserveRes = runCtx.ledger.reserve({
                  run_id: runCtx.runId,
                  phase: 'style',
                  provider: 'gemini-image',
                  model: `${(options as any)?.imageModel || ImageModel.NANO_BANANA_3}-${options?.resolution || '1K'}`,
                  purpose: 'style_refinement_turn'
                });
                if (reserveRes.allowed) {
                  buffer = await this.stylist.styleShot(shot, scene, sequence, {
                    ...options,
                    variations: 2
                  });
                  // Re-process shot media
                  await this.processShotMedia(shot, scene, sequence, buffer, options);
                  const refinedResults = await engine.runPostPhaseGates('style', sequence, scene.scene_id, shot.shot_id, vaultShotDir);
                  await this.checkGateEnforcement(runCtx, refinedResults, 'style', scene.scene_id, shot.shot_id);
                } else {
                  console.warn(`❌ Refinement blocked by budget cap: ${reserveRes.reason}`);
                  await this.checkGateEnforcement(runCtx, styleResults, 'style', scene.scene_id, shot.shot_id);
                }
              } else {
                await this.checkGateEnforcement(runCtx, styleResults, 'style', scene.scene_id, shot.shot_id);
              }
            }

            if (shouldMotion) {
              const motionResults = await engine.runPostPhaseGates('motion', sequence, scene.scene_id, shot.shot_id, vaultShotDir);
              await this.checkGateEnforcement(runCtx, motionResults, 'motion', scene.scene_id, shot.shot_id);
            }
          }
        }
        continue; // Skip the other modes
      }

      if (options?.contextual && this.imageProvider && !options?.mannequinEdit) {
        // --- Contextual Mode (Shared LLM Context) ---
        try {
          const { fixedContinuityBlock, labeledImages, imageDescriptions, mapping } = this.prepareSceneContinuity(scene, sequence, options);

          // Identify Anchor Props (props mentioned in the location prompt)
          const loc = sequence.locations?.find(l => l.id === scene.location_id);
          const anchorLabels = (sequence.props || [])
            .filter(prop => loc?.location_prompt.toLowerCase().includes(prop.id.toLowerCase()))
            .map(prop => mapping.get(`PROP_${prop.id}`) || `PROP_${prop.id}`);

          const sessionShots: SceneShot[] = [];

          // Cache master camera yaw for relative background direction computation
          try {
            const masterMetaPath = path.join(movieDir, 'blocking_3d', scene.scene_id, 'shots', 'shot_01', 'metadata.json');
            const fsSync = require('fs');
            if (fsSync.existsSync(masterMetaPath)) {
              const masterMeta = JSON.parse(fsSync.readFileSync(masterMetaPath, 'utf8'));
              if (typeof masterMeta.yaw_angle_degrees === 'number') {
                (scene as any)._masterYaw = masterMeta.yaw_angle_degrees;
              }
            }
          } catch (e) { /* fallback */ }

          for (const shot of scene.shots) {
            // Inject Blender's precise yaw_angle_degrees if available from metadata
            try {
              if (movieDir) {
                const metaPath = path.join(movieDir, 'blocking_3d', scene.scene_id, 'shots', shot.shot_id, 'metadata.json');
                const fsSync = require('fs');
                if (fsSync.existsSync(metaPath)) {
                  const metaStr = fsSync.readFileSync(metaPath, 'utf8');
                  const metaObj = JSON.parse(metaStr);
                  if (typeof metaObj.yaw_angle_degrees === 'number') {
                    if (!shot.camera) (shot as any).camera = {};
                    shot.camera.yaw_angle_degrees = metaObj.yaw_angle_degrees;
                  }
                }
              }
            } catch (e) {
              // Ignore metadata parsing errors
            }

            const isCourtroomScene = scene.standing_set_id === 'courtroom_main' ||
              scene.scene_bible?.set_id === 'courtroom_main_set' ||
              (scene.location_id || '').toLowerCase().includes('court') ||
              (scene.situational_setup || '').toLowerCase().includes('court');
            let prompt = this.prepareShotPrompt(shot, scene, sequence, { noBlockingDiagrams: options.noBlockingDiagrams });
            const shotLabeledImages: Record<string, Buffer> = {};
            try {
              const renderPath = path.join(movieDir, 'blocking_3d', scene.scene_id, 'shots', shot.shot_id, 'beauty.png');
              const buf = await fs.readFile(renderPath);
              shotLabeledImages['camera reference'] = buf;
              prompt += `\n\nPRESERVE THE GEOMETRY OF THE camera reference IMAGE EXACTLY. Do not move, rotate, scale, or remove any objects from the reference. Apply materials, lighting, reflections, and small dressing items only.`;
              if (isCourtroomScene) {
                prompt += `\n\n[BACKGROUND EXTRAS]\nThe mannequin silhouettes visible in the camera reference are anonymous background extras. Style them as photorealistic people in appropriate formal courtroom attire, maintaining their exact positions, poses, and scale from the reference. DO NOT add any new people beyond those shown as mannequins. DO NOT include any named or featured characters.`;
              }
              prompt = prompt.replace('{{BLENDER_IMAGE_DESC}}', 'camera reference - Absolute ground truth for camera angle, perspective, composition, and object placement.');

              // Region-conditioned character identity from Blender metadata
              try {
                const metaPath2 = path.join(movieDir, 'blocking_3d', scene.scene_id, 'shots', shot.shot_id, 'metadata.json');
                const metaBuf2 = await fs.readFile(metaPath2, 'utf8');
                const shotMeta = JSON.parse(metaBuf2);
                if (shotMeta.characters_in_frame?.length > 0) {
                  const identityBlock = this.buildCharacterIdentityBlock(
                    shotMeta.characters_in_frame, scene, sequence, mapping, undefined, shot.visual_details
                  );
                  if (identityBlock) {
                    prompt += `\n\n${identityBlock}`;
                  }
                }
              } catch (e2) { /* no metadata */ }
            } catch (e) {
              // Ignore if no blender image
            }
            prompt = prompt.replace('{{BLENDER_IMAGE_DESC}}\n', '').replace('{{BLENDER_IMAGE_DESC}}', '');
            sessionShots.push({
              prompt,
              metadata: { shot_id: shot.shot_id },
              labeledImages: Object.keys(shotLabeledImages).length > 0 ? shotLabeledImages : undefined
            });
          }

          // Generate all frames in one contextual run
          const skipValidation = options?.storyboard || options?.blockingMode === '3d';
          const imageProviderOptions: ImageProviderOptions = {
            labeledImages,
            anchorLabels,
            validator: skipValidation ? undefined : this.visionProvider,
            aspectRatio: options?.videoType === VideoType.MICRO_DRAMA ? "9:16" : "16:9",
            imageSize: options?.resolution || "1K",
            variations: options?.variations,
            scorer: this.imageValidator,
            outputDir: path.join(this.outputBaseDir, sequence.movie_id, 'vault', 'shots', scene.scene_id, 'turns')
          };

          let allBaseFramesExist = true;
          const shotBuffers: Buffer[] = [];
          for (const shot of scene.shots) {
            const expectedBaseFramePath = path.join(movieDir, 'vault', 'shots', scene.scene_id, shot.shot_id, 'base_frame.png');
            try {
              await fs.access(expectedBaseFramePath);
              shotBuffers.push(await fs.readFile(expectedBaseFramePath));
            } catch {
              allBaseFramesExist = false;
              break;
            }
          }

          if (!shouldStyle && allBaseFramesExist) {
            console.log(`    🖼  Contextual Mode: Reusing existing styled base frames for all shots in scene ${scene.scene_id}`);
            for (let i = 0; i < scene.shots.length; i++) {
              const shot = scene.shots[i];
              await this.processShotMedia(shot, scene, sequence, shotBuffers[i], options);
            }
          } else {
            const shotBuffers = await this.imageProvider.generateSceneShots(fixedContinuityBlock, sessionShots, imageProviderOptions);

            // Process media for each shot
            for (let i = 0; i < scene.shots.length; i++) {
              const shot = scene.shots[i];

              let buffer: Buffer = shotBuffers[i];

              await this.processShotMedia(shot, scene, sequence, buffer, options);
            }
          }
        } catch (error) {
          console.error(`❌ Contextual generation failed for scene ${scene.scene_id}:`, error);
        }
      } else {
        // --- Independent Mode (Traditional) ---

        for (let i = 0; i < scene.shots.length; i++) {
          const shot = scene.shots[i];
          console.log(`  🎥 Generating Shot: ${shot.shot_id}`);
          try {
            let finalImageBuffer: Buffer | undefined = undefined;

            // Inject Blender's precise yaw_angle_degrees if available from metadata
            try {
              const metaPath = path.join(movieDir, 'blocking_3d', scene.scene_id, 'shots', shot.shot_id, 'metadata.json');
              const fsSync = require('fs');
              if (fsSync.existsSync(metaPath)) {
                const metaStr = fsSync.readFileSync(metaPath, 'utf8');
                const metaObj = JSON.parse(metaStr);
                if (typeof metaObj.yaw_angle_degrees === 'number') {
                  if (!shot.camera) (shot as any).camera = {};
                  shot.camera.yaw_angle_degrees = metaObj.yaw_angle_degrees;
                }
                // Also cache the Blender camera_type (reliable acronym like 'OTS', 'MCU')
                if (metaObj.camera_type) {
                  shot.blender_camera_type = metaObj.camera_type;
                }
              }
            } catch (e) {
              // Ignore metadata parsing errors
            }

            const expectedBaseFramePath = path.join(movieDir, 'vault', 'shots', scene.scene_id, shot.shot_id, 'base_frame.png');
            let hasBaseFrame = false;
            try {
              await fs.access(expectedBaseFramePath);
              hasBaseFrame = true;
            } catch { }

            if (!shouldStyle && hasBaseFrame) {
              console.log(`    🖼  Reusing existing styled base frame: ${expectedBaseFramePath}`);
              finalImageBuffer = await fs.readFile(expectedBaseFramePath);
              shot.base_frame_path = expectedBaseFramePath;
            } else {
              if (options?.mannequinEdit) {
                try {
                  const renderPath = path.join(movieDir, 'blocking_3d', scene.scene_id, 'shots', shot.shot_id, 'beauty.png');
                  const buf = await fs.readFile(renderPath);
                  let blenderMeta: any;
                  try {
                    const metaPath = path.join(movieDir, 'blocking_3d', scene.scene_id, 'shots', shot.shot_id, 'metadata.json');
                    const metaBuf = await fs.readFile(metaPath, 'utf8');
                    blenderMeta = JSON.parse(metaBuf);
                  } catch (e) {
                    console.warn(`  ⚠️ No Blender metadata found for mannequin editing on ${shot.shot_id}.`);
                  }

                  const mannequinEditor = new MannequinEditor(
                    this.imageProvider!,
                    this.promptOptimizer,
                    (options as any)?.imageModel || ImageModel.NANO_BANANA_3
                  );

                  let priorStyledShotBuffer: Buffer | null = null;
                  const prevShot = this.findPriorShotInScene(shot, scene);
                  if (prevShot && this.styledCaches?.has(prevShot.shot_id)) {
                    priorStyledShotBuffer = this.styledCaches.get(prevShot.shot_id)!;
                  }

                  finalImageBuffer = await mannequinEditor.editShot(
                    buf,
                    blenderMeta,
                    scene,
                    sequence,
                    shot,
                    this.characterBuffers,
                    {
                      aspectRatio: options?.videoType === VideoType.MICRO_DRAMA ? "9:16" : "16:9",
                      imageSize: options?.resolution,
                      variations: (options as any)?.variations,
                      outputDir: path.join(this.outputBaseDir, sequence.movie_id, 'vault', 'shots', scene.scene_id, shot.shot_id, 'turns'),
                      continuityReference: priorStyledShotBuffer || undefined
                    }
                  );

                  // Handle mannequin edit ending frame for every shot
                  {
                    try {
                      const renderEndPath = path.join(movieDir, 'blocking_3d', scene.scene_id, 'shots', shot.shot_id, 'beauty_end.png');
                      const bufEnd = await fs.readFile(renderEndPath);
                      let blenderMetaEnd: any;
                      try {
                        const metaPathEnd = path.join(movieDir, 'blocking_3d', scene.scene_id, 'shots', shot.shot_id, 'metadata_end.json');
                        const metaBufEnd = await fs.readFile(metaPathEnd, 'utf8');
                        blenderMetaEnd = JSON.parse(metaBufEnd);
                      } catch (e) {
                        console.warn(`  ⚠️ No Blender metadata found for mannequin editing of ending frame on ${shot.shot_id}.`);
                      }

                      const finalImageBufferEnd = await mannequinEditor.editShot(
                        bufEnd,
                        blenderMetaEnd,
                        scene,
                        sequence,
                        shot,
                        this.characterBuffers,
                        {
                          aspectRatio: options?.videoType === VideoType.MICRO_DRAMA ? "9:16" : "16:9",
                          imageSize: options?.resolution,
                          variations: (options as any)?.variations,
                          outputDir: path.join(this.outputBaseDir, sequence.movie_id, 'vault', 'shots', scene.scene_id, shot.shot_id, 'turns'),
                          continuityReference: finalImageBuffer
                        }
                      );
                      const endFramePath = await this.vaultManager.saveShotAsset(scene.scene_id, shot.shot_id, 'end_frame.png', finalImageBufferEnd);
                      shot.end_frame_path = endFramePath;
                    } catch (err: any) {
                      console.error(`  ❌ Mannequin edit ending frame failed for shot ${shot.shot_id}: ${err.message}`);
                    }
                  }
                } catch (e: any) {
                  console.error(`  ❌ Mannequin edit generation failed for shot ${shot.shot_id}: ${e.message}`);
                }
              } else {
                let finalImagePrompt = this.prepareShotPrompt(shot, scene, sequence, { noBlockingDiagrams: options?.noBlockingDiagrams, includeContinuity: true });
                const { labeledImages, mapping } = this.getLabeledImageMapping(shot, scene, sequence);
                // Merge non-indexed references (shot type reference) if applicable
                if (!scene.scene_bible) {
                  const bestMatchKey = this.findBestShotTypeMatch(shot.camera.shot_type);
                  const shotTypeRefBuffer = bestMatchKey ? this.shotTypeBuffers.get(bestMatchKey) : null;
                  if (shotTypeRefBuffer) labeledImages['shot_type_reference'] = shotTypeRefBuffer;
                }

                try {
                  const renderPath = path.join(movieDir, 'blocking_3d', scene.scene_id, 'shots', shot.shot_id, 'beauty.png');
                  const buf = await fs.readFile(renderPath);
                  const blenderLabel = `image ${Object.keys(labeledImages).length + 1}`;
                  labeledImages[blenderLabel] = buf;
                  const shotAcronymExpansion: Record<string, string> = {
                    'EWS': 'Extreme Wide Shot', 'VWS': 'Very Wide Shot', 'WS': 'Wide Shot', 'MWS': 'Medium Wide Shot',
                    'MS': 'Medium Shot', 'MCU': 'Medium Close-Up', 'CU': 'Close-Up', 'ECU': 'Extreme Close-Up',
                    'OTS': 'Over-The-Shoulder', 'POV': 'Point of View', 'INSERT': 'Insert Shot'
                  };
                  let expandedName = shotAcronymExpansion[shot.camera.shot_type] || shot.camera.shot_type;
                  const bestMatchKey = this.findBestShotTypeMatch(shot.camera.shot_type);
                  let shotTypeDescription = bestMatchKey ? this.shotTypeDescriptionMap.get(bestMatchKey) : null;
                  let focusTarget = '';

                  let blenderMeta: any;
                  try {
                    const metaPath = path.join(movieDir, 'blocking_3d', scene.scene_id, 'shots', shot.shot_id, 'metadata.json');
                    const metaBuf = await fs.readFile(metaPath, 'utf8');
                    blenderMeta = JSON.parse(metaBuf);
                    if (blenderMeta.camera_type && blenderMeta.camera_type !== 'Unknown') {
                      expandedName = shotAcronymExpansion[blenderMeta.camera_type] || blenderMeta.camera_type;
                      if (blenderMeta.camera_use_for && blenderMeta.camera_use_for.length > 0) {
                        shotTypeDescription = `Intended for: ${blenderMeta.camera_use_for.join(', ')}`;
                      }
                      if (blenderMeta.camera.toLowerCase().includes('master') || (blenderMeta.camera_use_for && blenderMeta.camera_use_for.some((u: string) => u.toLowerCase().includes('master') || u.toLowerCase().includes('establishing')))) {
                        focusTarget = ' showing the overall scene';
                      }
                      // OTS: describe the shoulder relationship clearly
                      // Camera name "CAM_ots_b_over_a" means: OTS of B (subject), shot over A's shoulder (foreground).
                      // match[1] = subject (far, in focus), match[2] = foreground shoulder (near, out of focus).
                      const otsMatch = blenderMeta.camera.match(/CAM_ots_([a-z])_over_([a-z])/i);
                      if (otsMatch && blenderMeta.slots) {
                        const subjectSlot = `ACTOR_${otsMatch[1].toUpperCase()}`;
                        const foregroundSlot = `ACTOR_${otsMatch[2].toUpperCase()}`;
                        const subjectChar = blenderMeta.slots[subjectSlot]?.character_id || subjectSlot;
                        const foregroundChar = blenderMeta.slots[foregroundSlot]?.character_id || foregroundSlot;

                        const resolvedSubject = this.resolveCharacterId(subjectChar, sequence) || subjectChar;
                        const resolvedForeground = this.resolveCharacterId(foregroundChar, sequence) || foregroundChar;

                        focusTarget = ` over ${this.capitalizeWords(resolvedForeground)}'s shoulder to ${this.capitalizeWords(resolvedSubject)}`;
                      }

                      // INSERT: focus on the hero prop, not a character.
                      // Per-prop cameras are named CAM_insert_hero_N — derive the
                      // target prop from the matching HERO_PROP_N slot in the binding.
                      if (blenderMeta.camera_type === 'INSERT' ||
                        (blenderMeta.camera_use_for && blenderMeta.camera_use_for.includes('object_focus'))) {
                        const insertMatch = blenderMeta.camera?.match(/CAM_insert_hero_(\d+)/);
                        if (insertMatch && blenderMeta.slots) {
                          const heroSlot = `HERO_PROP_${insertMatch[1]}`;
                          const slotData = blenderMeta.slots[heroSlot];
                          if (slotData?.asset) {
                            focusTarget = ` focusing on ${slotData.asset.replace(/_/g, ' ').toUpperCase()}`;
                          } else if (slotData?.description_override) {
                            focusTarget = ` focusing on the hero prop`;
                          }
                        }
                        // Fallback: try sequence props list
                        if (!focusTarget) {
                          const heroProp = (sequence.props || []).find(p => (p as any).is_hero || (p as any).category === 'hero');
                          if (heroProp) {
                            focusTarget = ` focusing on ${heroProp.id}`;
                          } else if (sequence.props && sequence.props.length > 0) {
                            focusTarget = ` focusing on ${sequence.props[0].id}`;
                          } else {
                            focusTarget = ' focusing on the hero prop on the table';
                          }
                        }
                      }

                      // Derive focusTarget from Blender's subject character if not already set by OTS/INSERT/master
                      if (!focusTarget && blenderMeta.characters_in_frame?.length > 0) {
                        const subjectChar = blenderMeta.characters_in_frame.find((c: any) => c.role_in_shot === 'subject' && c.facing_camera);
                        if (subjectChar) {
                          const resolvedSubject = this.resolveCharacterId(subjectChar.character_id, sequence) || subjectChar.character_id;
                          focusTarget = ` focusing on ${this.capitalizeWords(resolvedSubject)}`;
                        }
                      }
                    }
                  } catch (e) {
                    // Ignore metadata parsing errors
                  }

                  // Fallback: if Blender metadata didn't provide a focus target, scan visual_details
                  if (!focusTarget) {
                    let focusId = shot.dialogue?.speaker_id;
                    if (!focusId) {
                      const mentionedChar = sequence.characters.find(c => shot.visual_details.toLowerCase().includes(c.id.toLowerCase()));
                      if (mentionedChar) focusId = mentionedChar.id;
                    }
                    if (focusId) {
                      const resolvedFocus = this.resolveCharacterId(focusId, sequence) || focusId;
                      focusTarget = ` focusing on ${this.capitalizeWords(resolvedFocus)}`;
                    }
                  }

                  const isCourtroomScene = scene.standing_set_id === 'courtroom_main' ||
                    scene.scene_bible?.set_id === 'courtroom_main_set' ||
                    (scene.location_id || '').toLowerCase().includes('court') ||
                    (scene.situational_setup || '').toLowerCase().includes('court');
                  const hasCharacters = !!(scene.scene_bible && scene.scene_bible.cast && scene.scene_bible.cast.length > 0);
                  let placeholderInstructions = '';
                  if (hasCharacters) {
                    let mannequinText = '';
                    if (isCourtroomScene) {
                      mannequinText = `
[MANNEQUIN PLACEHOLDERS]
The blocky mannequins with spherical heads in the camera reference BLENDER_BEAUTY represent both named characters and anonymous background extras.
- For the featured/named characters (Judge, Lawyers, Defendant, Witness), replace their corresponding mannequins with the photorealistic, real human characters specified in the character reference sheets, matching their visual descriptions and attire exactly.
- For all other mannequins, these are anonymous background extras. Style them as photorealistic people in appropriate attire, maintaining their exact positions, poses, and scale from reference background image(s).
Only replace these existing mannequins with real humans. DO NOT add any extra human characters or people in the scene if there are no mannequins representing them.`;
                    } else {
                      mannequinText = `
[MANNEQUIN PLACEHOLDERS]
The blocky mannequins with spherical heads in the camera reference BLENDER_BEAUTY are just spatial placeholders. You must replace them with the photorealistic, real human characters specified in the character reference sheets, maintaining their exact pose, scale, and screen position from BLENDER_BEAUTY. Only replace these existing mannequins with real humans. DO NOT add any extra human characters or people in the scene if there are no mannequins representing them.`;
                    }

                    placeholderInstructions = `${mannequinText}

[PROPS PLACEHOLDERS]
The blocky props (e.g. tables, chairs, etc) in the camera reference BLENDER_BEAUTY are just spatial placeholders. You must replace them with photorealistic, real props, maintaining their exact pose, scale, and screen position from BLENDER_BEAUTY.

[OFF-SCREEN ELEMENTS PROTECTION]
Only include characters and props that are explicitly visible in the camera reference BLENDER_BEAUTY (for example, because the shot is a close-up or looking in a different direction).

[HANDS & ACTIONS PROTECTION]
Characters should have their hands resting naturally and EMPTY unless the [SHOT_DELTA] explicitly describes them holding an item or performing a specific hand action. Do not make them hold props just because the props are mentioned in the scene setup. Characters must NOT touch, take off, adjust, or put on any glasses, hats, or other accessories they are wearing; if they wear glasses, they must keep them on and untouched throughout the shot.`;
                  } else {
                    placeholderInstructions = `
[PROPS PLACEHOLDERS]
The blocky props (e.g. tables, chairs, etc) in the camera reference BLENDER_BEAUTY are just spatial placeholders. You must replace them with photorealistic, real props, maintaining their exact pose, scale, and screen position from BLENDER_BEAUTY.

[OFF-SCREEN ELEMENTS PROTECTION]
Only include props that are explicitly visible in the camera reference BLENDER_BEAUTY (for example, because the shot is a close-up or looking in a different direction).`;
                  }

                  const resolvedShotType = shotAcronymExpansion[shot.camera.shot_type] || shot.camera.shot_type;
                  const cameraTypeDesc = expandedName === resolvedShotType ? expandedName : `${expandedName} (${resolvedShotType})`;

                  finalImagePrompt += `

[CAMERA & PERSPECTIVE LOCK]
The camera reference BLENDER_BEAUTY is a ${cameraTypeDesc}${focusTarget}. ${shotTypeDescription ? `(${shotTypeDescription}) ` : ''}It is a strict 3D blocking reference. It is your absolute ground truth for the camera view. YOU MUST EXACTLY MATCH AND REPLICATE the camera angle, perspective, composition, and object placement shown in the camera reference BLENDER_BEAUTY.
${placeholderInstructions}`;

                  // Region-conditioned character identity from Blender metadata
                  if (blenderMeta?.characters_in_frame?.length > 0) {
                    const identityBlock = this.buildCharacterIdentityBlock(
                      blenderMeta.characters_in_frame, scene, sequence, mapping, blenderMeta.camera_type, shot.visual_details
                    );
                    if (identityBlock) {
                      finalImagePrompt += `\n\n${identityBlock}`;
                    }
                  }

                  // Background Anchor Images — attach the dominant wall reference(s)
                  // so the model copies the wall's visual identity pixel-for-pixel
                  // instead of re-interpreting a text description.
                  const bgAnchors = blenderMeta?.background_anchor_paths;
                  if (bgAnchors) {
                    const wallLabels: string[] = [];
                    const wallPositions: string[] = [];

                    const attachWall = async (wallPath: string, wallDir: string, positionStr: string) => {
                      try {
                        const vaultDir = path.join(this.vaultManager!.getVaultPath(), 'locations', scene.location_id);
                        const basename = path.basename(wallPath);
                        const fullPath = path.join(vaultDir, `anchor_${basename}`);
                        const wallBuf = await fs.readFile(fullPath);
                        const wallLabel = `image ${Object.keys(labeledImages).length + 1}`;
                        labeledImages[wallLabel] = wallBuf;
                        finalImagePrompt = finalImagePrompt.replace('{{BLENDER_IMAGE_DESC}}', `{{BLENDER_IMAGE_DESC}}\n${wallLabel} - Reference image for the ${positionStr}.`);
                        wallLabels.push(wallLabel);
                        wallPositions.push(positionStr);
                        console.log(`    🖼  Attached ${wallDir} wall anchor as ${wallLabel} (${positionStr})`);
                      } catch (e) {
                        // Wall anchor not available — text-only fallback
                      }
                    };

                    let positionA = 'background';
                    let positionB = 'background';
                    let positionC = 'background';

                    if (bgAnchors.dominant_wall && bgAnchors.secondary_wall && bgAnchors.tertiary_wall) {
                      const dirA = bgAnchors.dominant_wall_dir || 'north';
                      const dirB = bgAnchors.secondary_wall_dir || 'west';
                      const dirC = bgAnchors.tertiary_wall_dir || 'east';

                      const cardinals = ['north', 'east', 'south', 'west'];
                      const idxA = cardinals.indexOf(dirA);
                      const leftDir = idxA !== -1 ? cardinals[(idxA + 3) % 4] : dirB;
                      const rightDir = idxA !== -1 ? cardinals[(idxA + 1) % 4] : dirC;

                      const positions: Record<string, string> = {
                        [dirA]: 'center of the background',
                        [leftDir]: 'left side of the background',
                        [rightDir]: 'right side of the background'
                      };

                      positionA = positions[dirA] || 'center of the background';
                      positionB = positions[dirB] || 'left side of the background';
                      positionC = positions[dirC] || 'right side of the background';
                    } else if (bgAnchors.dominant_wall && bgAnchors.secondary_wall) {
                      const dirA = bgAnchors.dominant_wall_dir || 'north';
                      const dirB = bgAnchors.secondary_wall_dir || 'east';

                      const isLeftOf = (a: string, b: string) => {
                        if (a === 'north' && b === 'east') return true;
                        if (a === 'east' && b === 'south') return true;
                        if (a === 'south' && b === 'west') return true;
                        if (a === 'west' && b === 'north') return true;
                        return false;
                      };

                      if (isLeftOf(dirA, dirB)) {
                        positionA = 'left side of the background';
                        positionB = 'right side of the background';
                      } else {
                        positionA = 'right side of the background';
                        positionB = 'left side of the background';
                      }
                    }

                    if (bgAnchors.dominant_wall) {
                      await attachWall(bgAnchors.dominant_wall, bgAnchors.dominant_wall_dir || 'background', positionA);
                    }
                    if (bgAnchors.secondary_wall) {
                      await attachWall(bgAnchors.secondary_wall, bgAnchors.secondary_wall_dir || 'background', positionB);
                    }
                    if (bgAnchors.tertiary_wall) {
                      await attachWall(bgAnchors.tertiary_wall, bgAnchors.tertiary_wall_dir || 'background', positionC);
                    }

                    // Build the prompt reference block for all attached walls
                    if (wallLabels.length > 0) {
                      finalImagePrompt += `\n\n[BACKGROUND WALL REFERENCE]`;
                      for (let wi = 0; wi < wallLabels.length; wi++) {
                        finalImagePrompt += `\n${wallLabels[wi]} is the canonical reference for the ${wallPositions[wi]} visible behind the subject.`;
                      }
                      finalImagePrompt += `\nThe wall materials, layout, fixtures, and dressing MUST match the wall reference images.`;
                      finalImagePrompt += `\nCamera angle may differ — preserve the wall's identity (what is on it, where, what it's made of).`;
                      finalImagePrompt += `\nPreserve any background people in the wall references as anonymous extras.`;
                    }
                  }

                  finalImagePrompt += `\n\n[FINAL CHECKLIST]
Before generating the final image, verify:
1. Does the output match BLENDER_BEAUTY’s camera angle and crop?
2. Are all the people in the exact same screen positions as the mannequins?
3. Are all the people in the correct posture?
4. Are all the people facing the correct direction?
5. Are all furniture and props in the exact same screen positions as in BLENDER_BEAUTY?
6. Are all the mannequins styled as photorealistic people?
7. Are there exactly the same number of people as the mannequins in BLENDER_BEAUTY?
8. Does the background and background walls match the given background reference images(s)?
`;

                  finalImagePrompt = finalImagePrompt.replace(/BLENDER_BEAUTY/g, blenderLabel);
                  finalImagePrompt = finalImagePrompt.replace('{{BLENDER_IMAGE_DESC}}', `${blenderLabel} - Camera reference image. Absolute ground truth for camera angle, perspective, composition, and object placement.`);
                } catch (e) {
                  console.warn(`  ⚠️ No Blender beauty image for ${shot.shot_id}: ${(e as Error).message}`);
                }
                finalImagePrompt = finalImagePrompt.replace('{{BLENDER_IMAGE_DESC}}\n', '').replace('{{BLENDER_IMAGE_DESC}}', '');

                finalImageBuffer = await this.generateValidatedImage(finalImagePrompt, {
                  labeledImages,
                  aspectRatio: options?.videoType === VideoType.MICRO_DRAMA ? "9:16" : "16:9",
                  validator: undefined, // Validation is permanently bypassed for shot generation
                  imageSize: options?.resolution,
                  variations: options?.variations,
                  scorer: this.imageValidator,
                  outputDir: path.join(this.outputBaseDir, sequence.movie_id, 'vault', 'shots', scene.scene_id, shot.shot_id, 'turns')
                });
              }
            }

            if (!finalImageBuffer) throw new Error('Failed to generate final image buffer');
            await this.processShotMedia(shot, scene, sequence, finalImageBuffer, options);
          } catch (error) {
            console.error(`    ❌ Shot ${shot.shot_id} failed:`, error);
          }
        }
      }
    }
    console.log('✅ Phase 4 complete.');
  }

  private async generateShotBlocking(shot: MovieShot, scene: MovieScene, sequence: MovieSequence, options?: { noBlockingDiagrams?: boolean, resolution?: string }): Promise<void> {
    if (!this.vaultManager) throw new Error('VaultManager not initialized');
    console.log(`    📐 Shot Blocking Diagram for ${shot.shot_id}...`);
    let blockingBuffer: Buffer;

    if (shot.relational_blocking || shot.blocking_data) {
      console.log(`      🎨 Using programmatic renderer for ${shot.shot_id}...`);
      const blockingSource = shot.relational_blocking || shot.blocking_data;
      const foundScene = sequence.scenes.find(s => s.scene_id === scene.scene_id) as any;
      const sceneBlocking = foundScene?.relational_blocking || foundScene?.blocking_data;

      if (sceneBlocking && !shot.relational_blocking) {
        // Legacy inheritance logic
        shot.blocking_data!.room_dimensions = shot.blocking_data!.room_dimensions || (sceneBlocking as any).room_dimensions;
        const shotPropIds = new Set((shot.blocking_data!.props || []).map((p: any) => p.id));
        const inheritedProps = ((sceneBlocking as any).props || []).filter((p: any) => !shotPropIds.has(p.id));
        shot.blocking_data!.props = [...(shot.blocking_data!.props || []), ...inheritedProps];
        const shotActorIds = new Set((shot.blocking_data!.actors || []).map((a: any) => a.id));
        const inheritedActors = ((sceneBlocking as any).actors || []).filter((a: any) => !shotActorIds.has(a.id));
        shot.blocking_data!.actors = [...(shot.blocking_data!.actors || []), ...inheritedActors];
      }
      blockingBuffer = await this.blockingRenderer.render(blockingSource, shot, scene, sequence.metadata.title);
    } else {
      console.warn(`      ⚠️ Missing ground truth spatial data for ${shot.shot_id}. Falling back to image generation...`);
      const shotBlockingLabeledImages: Record<string, Buffer> = {};
      const globalBlocking = this.globalBlockingBuffers.get(scene.scene_id);
      if (globalBlocking) shotBlockingLabeledImages['global_scene_setup'] = globalBlocking;
      if (this.blockingStyleBuffer) shotBlockingLabeledImages['blocking_style_reference'] = this.blockingStyleBuffer;

      const bestMatchKey = shot.camera ? this.findBestShotTypeMatch(shot.camera.shot_type) : null;
      const shotTypeRefBuffer = bestMatchKey ? this.shotTypeBuffers.get(bestMatchKey) : null;
      const shotTypeDescription = bestMatchKey ? this.shotTypeDescriptionMap.get(bestMatchKey) : null;
      if (shotTypeRefBuffer) shotBlockingLabeledImages['shot_type_reference'] = shotTypeRefBuffer;

      const yaw = shot.camera?.yaw_angle_degrees || 0;
      const type = shot.camera?.shot_type || 'WS';

      let blockingPrompt = `Technical blocking diagram for specific shot: ${shot.visual_details}. 
        CAMERA PLACEMENT: The camera is positioned at ${yaw} degrees yaw, configured as a ${type}.
        ACTION: Place the CAMERA ICON in the correct position for this specific shot. 
        STRICT REQUIREMENT: There MUST be EXACTLY ONE camera icon in this diagram.
        ${!options?.noBlockingDiagrams ? 'STRICT REQUIREMENT: The positions of actors and props MUST follow the REFERENCE GLOBAL_SCENE_SETUP.' : ''}`;

      if (shotTypeDescription) blockingPrompt += `\nSHOT TYPE DEFINITION: ${shotTypeDescription}.`;
      blockingPrompt += `\n${this.BLOCKING_STYLE}`;

      blockingBuffer = await this.generateValidatedImage(blockingPrompt, {
        labeledImages: shotBlockingLabeledImages,
        aspectRatio: "1:1",
        allowText: true,
        imageSize: options?.resolution
      });
    }
    shot.blocking_diagram_path = await this.vaultManager.saveShotAsset(scene.scene_id, shot.shot_id, 'blocking_diagram.png', blockingBuffer);
  }



  private getFurnitureDisplayName(id: string, standingSetId?: string): string {
    const cleanId = id.toLowerCase();

    if (standingSetId === 'courtroom_main') {
      if (cleanId.includes('table_w') || cleanId.includes('defense_table')) return "Defense counsel table";
      if (cleanId.includes('table_e') || cleanId.includes('prosecution_table')) return "Prosecution counsel table";
      if (cleanId.includes('bench') || cleanId.includes('platform')) return "Judge's bench";
      if (cleanId.includes('witness_desk') || cleanId.includes('witness_partition') || cleanId.includes('witness_chair')) return "Witness stand";
      if (cleanId.includes('lectern')) return "Lectern pod";
      if (cleanId.includes('jury')) return "Jury box";
      if (cleanId.includes('bar')) return "Courtroom bar railing";
      if (cleanId.includes('pew_w')) return "West spectator pews";
      if (cleanId.includes('pew_e')) return "East spectator pews";
    }

    // Generic fallback mapping across other sets
    if (cleanId.includes('desk') && cleanId.includes('judge')) return "Judge's desk";
    if (cleanId.includes('desk')) return "Desk";
    if (cleanId.includes('table')) return "Table";
    if (cleanId.includes('bench')) return "Bench";
    if (cleanId.includes('bed')) return "Bed";
    if (cleanId.includes('sofa') || cleanId.includes('couch')) return "Sofa";
    if (cleanId.includes('counter')) return "Counter";
    if (cleanId.includes('bar')) return "Bar counter";
    if (cleanId.includes('cabinet')) return "Cabinet";
    if (cleanId.includes('bookcase') || cleanId.includes('bookshelves')) return "Bookshelves";
    if (cleanId.includes('armchair')) return "Armchair";

    // Fallback: capitalize and clean underscores
    return id.replace(/_/g, ' ').split(' ').map(w => w.charAt(0).toUpperCase() + w.slice(1).toLowerCase()).join(' ');
  }

  private loadShotMetadataSync(movieDir: string, sceneId: string, shotId: string): any {
    try {
      const fsSync = require('fs');
      let metaPath = path.join(movieDir, 'blocking_3d', sceneId, 'shots', shotId, 'metadata.json');
      if (!fsSync.existsSync(metaPath)) {
        metaPath = path.join(path.dirname(movieDir), 'blocking_3d', sceneId, 'shots', shotId, 'metadata.json');
      }
      if (fsSync.existsSync(metaPath)) {
        const metaStr = fsSync.readFileSync(metaPath, 'utf8');
        return JSON.parse(metaStr);
      }
    } catch (e) {
      // ignore
    }
    return null;
  }

  private preparePropStagingText(scene: MovieScene, sequence?: MovieSequence, shotMeta?: any): string {
    if (!scene.relational_blocking) return '';

    const lines: string[] = [];

    const replaceDirection = (str: string) => {
      let s = str.replace(/_/g, ' ');
      s = s.replace(/\bN\b/g, 'back')
        .replace(/\bS\b/g, 'front')
        .replace(/\bE\b/g, 'right')
        .replace(/\bW\b/g, 'left')
        .replace(/\bNE\b/g, 'back-right')
        .replace(/\bNW\b/g, 'back-left')
        .replace(/\bSE\b/g, 'front-right')
        .replace(/\bSW\b/g, 'front-left');
      return s;
    };

    const capitalizeWords = (s: string) => {
      return s.split(/\s+/).map(w => w.charAt(0).toUpperCase() + w.slice(1).toLowerCase()).join(' ');
    };

    const formatPropName = (id: string): string => {
      const clean = id.replace(/_/g, ' ').trim();
      const cleanLower = clean.toLowerCase();
      const propWords = cleanLower.split(/\s+/);

      // If the prop ID contains a character name (e.g. "water_glass_mark"),
      // strip the name and use the remaining words as the prop label.
      // Don't inject character names — the AI model doesn't know them.
      if (scene.scene_bible?.cast) {
        for (const char of scene.scene_bible.cast) {
          const castIdLower = char.id.toLowerCase();
          const castWords = castIdLower.split(/[^a-z0-9]/).filter(Boolean);

          const matchingWord = propWords.find(pw => castWords.some(cw => cw === pw));
          if (matchingWord) {
            const baseWords = propWords.filter(pw => pw !== matchingWord);
            return capitalizeWords(baseWords.join(' ') || clean);
          }
        }
      }

      if (sequence?.characters) {
        for (const char of sequence.characters) {
          const charIdLower = char.id.toLowerCase();
          const charWords = charIdLower.split(/[^a-z0-9]/).filter(Boolean);

          const matchingWord = propWords.find(pw => charWords.some(cw => cw === pw));
          if (matchingWord) {
            const baseWords = propWords.filter(pw => pw !== matchingWord);
            return capitalizeWords(baseWords.join(' ') || clean);
          }
        }
      }

      return capitalizeWords(clean);
    };

    const getVerb = (name: string): string => {
      const clean = name.toLowerCase().replace(/_/g, ' ').trim();
      const words = clean.split(' ');
      const lastWord = words[words.length - 1];
      if (lastWord.endsWith('s') && !lastWord.endsWith('ss')) {
        return 'are';
      }
      return 'is';
    };

    const formatFurnitureName = (name: string): string => {
      let clean = name.replace(/_/g, ' ').trim();
      const lower = clean.toLowerCase();

      let formatted = clean;
      if (lower.startsWith('table ')) {
        formatted = `${lower.slice(6)} table`;
      } else if (lower.endsWith(' table')) {
        formatted = lower;
      } else if (lower.startsWith('bench ')) {
        const val = lower.slice(6);
        formatted = `${val === 'judge' ? "judge's" : val} bench`;
      } else if (lower.endsWith(' bench')) {
        const val = lower.slice(0, lower.length - 6).trim();
        formatted = `${val === 'judge' ? "judge's" : val} bench`;
      } else if (lower.startsWith('chair ')) {
        formatted = `${lower.slice(6)} chair`;
      } else if (lower.endsWith(' chair')) {
        formatted = lower;
      } else if (lower.startsWith('stand ')) {
        formatted = `${lower.slice(6)} stand`;
      } else if (lower.endsWith(' stand')) {
        formatted = lower;
      } else if (lower.startsWith('box ')) {
        formatted = `${lower.slice(4)} box`;
      } else if (lower.endsWith(' box')) {
        formatted = lower;
      } else {
        formatted = replaceDirection(name);
      }

      let result = formatted.split(/\s+/).map(w => {
        const wl = w.toLowerCase();
        if (wl.startsWith("judge")) {
          return wl.charAt(0).toUpperCase() + wl.slice(1);
        }
        return wl;
      }).join(' ');

      const lowerResult = result.toLowerCase();
      if (!lowerResult.startsWith('the ') && !lowerResult.startsWith('a ') && !lowerResult.startsWith('an ')) {
        const nouns = ['table', 'bench', 'chair', 'stand', 'box', 'lectern', 'podium', 'desk', 'bar', 'gallery', 'witness'];
        if (nouns.some(n => lowerResult.includes(n))) {
          result = `the ${result}`;
        }
      }
      return result;
    };

    // Build a mapping from character ID -> mannequin color so placement
    // descriptions reference the visible colored figure (e.g. "the RED
    // figure") instead of character names the AI model doesn't know.
    const charToColor = new Map<string, string>();
    if (shotMeta?.characters_in_frame) {
      for (const c of shotMeta.characters_in_frame) {
        if (c.character_id && c.mannequin_color) {
          charToColor.set(c.character_id.toLowerCase(), c.mannequin_color.toUpperCase());
        }
      }
    }

    const getColorLabel = (charId: string): string => {
      const color = charToColor.get(charId.toLowerCase());
      return color ? `the ${color} figure` : `the nearby figure`;
    };

    const getOwnerString = (id: string, anchor: string) => {
      let ownerStr = '';
      if (scene.scene_bible?.cast) {
        for (const char of scene.scene_bible.cast) {
          const charName = char.id.toLowerCase();
          if (id.toLowerCase().includes(charName) || (anchor && anchor.toLowerCase().includes(charName))) {
            ownerStr = ` in front of ${getColorLabel(char.id)}`;
            break;
          }
        }
      }
      return ownerStr;
    };

    const getTablePlacementDetail = (offsetLocal: any) => {
      if (!offsetLocal || !Array.isArray(offsetLocal)) return '';
      const [ox, oy] = offsetLocal;
      const actors = scene.scene_bible?.cast || [];
      const actorA = actors.find((a: any) => a.position_m && a.position_m[1] > 0)?.id || 'ACTOR_A';
      const actorB = actors.find((a: any) => a.position_m && a.position_m[1] < 0)?.id || 'ACTOR_B';

      const actorALabel = getColorLabel(actorA);
      const actorBLabel = getColorLabel(actorB);

      if (Math.abs(ox) < 0.08 && Math.abs(oy) < 0.08) {
        return ` in the center of the table between the two figures`;
      } else if (oy > 0.15 && Math.abs(ox) < 0.08) {
        return ` directly in front of ${actorALabel}`;
      } else if (oy < -0.15 && Math.abs(ox) < 0.08) {
        return ` directly in front of ${actorBLabel}`;
      } else if (ox < -0.08 && oy > 0.05) {
        return ` to the right of ${actorALabel}`;
      } else if (ox > 0.08 && oy > 0.05) {
        return ` to the left of ${actorALabel}`;
      } else if (ox < -0.08 && oy < -0.05) {
        return ` to the left of ${actorBLabel}`;
      } else if (ox > 0.08 && oy < -0.05) {
        return ` to the right of ${actorBLabel}`;
      } else if (ox < -0.08) {
        return ` between the two figures, closer to ${actorALabel}`;
      } else if (ox > 0.08) {
        return ` between the two figures, closer to ${actorALabel}`;
      }
      return '';
    };

    const cameraType = (shotMeta?.camera_type || '').toUpperCase();
    const isTightShot = ['CU', 'MCU', 'INSERT'].includes(cameraType);

    // Parse furniture/props — skip structural set pieces (benches, stands,
    // lecterns, jury boxes, etc.) since those are part of the standing set
    // and already described in SPATIAL LAYOUT or the set description.
    // Matches any underscore-delimited segment: witness_stand_1 matches "stand".
    const STRUCTURAL_SEGMENT = /(?:_|^)(?:bench|stand|lectern|jury|bar|pew|podium|railing|platform|stair|door)(?:_|$)/i;
    if (!isTightShot && scene.relational_blocking.furniture && Array.isArray(scene.relational_blocking.furniture)) {
      scene.relational_blocking.furniture.forEach((item: any) => {
        if (!item.anchor || item.anchor.startsWith('room.')) return;
        // Skip structural furniture (chairs, tables, benches, stands, etc.)
        const idLower = (item.id || '').toLowerCase();
        const assetLower = (item.asset || '').toLowerCase();
        if (idLower.includes('chair') || assetLower.includes('chair')) return;
        if (idLower.includes('table') || assetLower.includes('table')) return;
        if (STRUCTURAL_SEGMENT.test(idLower)) return;
        if (STRUCTURAL_SEGMENT.test(assetLower)) return;

        let description = `${formatPropName(item.id)}`;
        const owner = getOwnerString(item.id, item.anchor);

        let placementDetail = '';
        if (item.anchor.toLowerCase().includes('table') && item.offset_local && Array.isArray(item.offset_local)) {
          placementDetail = getTablePlacementDetail(item.offset_local);
        }

        const formattedPropNameStr = formatPropName(item.id);
        const verb = getVerb(formattedPropNameStr);

        let screenSideAnnot = '';
        if (shotMeta?.furniture_in_frame?.length > 0) {
          const anchorLower = item.anchor.toLowerCase();
          const matchedFurniture = shotMeta.furniture_in_frame.find((f: any) => {
            const fIdLower = f.id.toLowerCase();
            return anchorLower.includes(fIdLower) || fIdLower.includes(anchorLower.replace(/_zone|courtroom_main\./g, ''));
          });
          if (matchedFurniture) {
            screenSideAnnot = ` (on the ${matchedFurniture.screen_side} side of frame)`;
          }
        }

        // Always split on '.' to separate furniture ID from snap point name
        const anchorBase = item.anchor.split('.')[0];
        if (placementDetail) {
          description += ` ${verb} positioned on top of ${formatFurnitureName(anchorBase)}${screenSideAnnot}${placementDetail}`;
        } else if (item.anchor.includes('.surface') || item.anchor.includes('.top')) {
          description += ` ${verb} positioned on top of ${formatFurnitureName(anchorBase)}${screenSideAnnot}${owner}`;
        } else {
          description += ` ${verb} placed at the ${formatFurnitureName(anchorBase)}${screenSideAnnot}${owner}`;
        }
        lines.push(description);
      });
    }

    // Generate prop staging text from the compiled slots
    const compiledSlots = scene.compiled_slots;
    if (compiledSlots) {
      for (const [slotId, slotVal] of Object.entries(compiledSlots)) {
        if (!slotId.startsWith('HERO_PROP_')) continue;
        const sv = slotVal as any;
        if (!sv?.asset) continue;

        const propName = formatPropName(sv.asset);
        let placementDetail = '';
        if (sv.default_location && Array.isArray(sv.default_location)) {
          placementDetail = getTablePlacementDetail(sv.default_location);
        }

        const verb = getVerb(propName);
        if (placementDetail) {
          lines.push(`${propName} ${verb} on the table${placementDetail}`);
        } else {
          lines.push(`${propName} ${verb} on the table`);
        }
      }
    } else if (scene.relational_blocking.hand_props && Array.isArray(scene.relational_blocking.hand_props)) {
      // Build set of visible character IDs from shot metadata so we can
      // filter out props belonging to off-screen characters.
      const visibleCharIds = new Set<string>();
      if (shotMeta?.characters_in_frame) {
        for (const c of shotMeta.characters_in_frame) {
          if (c.character_id) visibleCharIds.add(c.character_id.toLowerCase());
        }
      }

      scene.relational_blocking.hand_props.forEach((prop: any) => {
        // Determine the prop's owner from held_by, or infer from the prop ID
        const propOwner = prop.held_by || '';
        const propIdLower = (prop.id || '').toLowerCase();

        // If we know which characters are visible, only include props
        // that belong to a visible character or have no owner association.
        if (visibleCharIds.size > 0) {
          // Check if any visible character's name appears in the prop owner or ID
          const ownerLower = propOwner.toLowerCase();
          const isOwnedByVisible = Array.from(visibleCharIds).some(charId => {
            const charWords = charId.split(/\s+/);
            // Match if any word of the character name appears in the prop ID or owner
            return charWords.some(w => w.length > 2 && (propIdLower.includes(w) || ownerLower.includes(w)));
          });
          // If the prop has an identifiable owner and they're not visible, skip it
          const hasOwnerHint = propOwner || scene.scene_bible?.cast?.some((c: any) => {
            const cWords = c.id.toLowerCase().split(/\s+/);
            return cWords.some((w: string) => w.length > 2 && propIdLower.includes(w));
          });
          if (hasOwnerHint && !isOwnedByVisible) return;
        }

        // For tight shots, only include props actively held by a character
        // (not props resting on furniture, since the furniture isn't visible)
        if (isTightShot && !prop.held_by) return;

        // For props resting on furniture, skip if the furniture is off-screen.
        // Check if the furniture base name appears in furniture_in_frame.
        if (prop.on && !prop.held_by && shotMeta?.furniture_in_frame?.length > 0) {
          const onBase = prop.on.split('.')[0].toLowerCase();
          const furnitureVisible = shotMeta.furniture_in_frame.some((f: any) => {
            const fId = (f.id || '').toLowerCase();
            return fId.includes(onBase) || onBase.includes(fId);
          });
          if (!furnitureVisible) return;
        }

        const formattedProp = formatPropName(prop.id);
        let description = `${formattedProp} ${getVerb(formattedProp)}`;

        if (prop.held_by) {
          const resolvedHeldBy = sequence ? (this.resolveCharacterId(prop.held_by, sequence) || prop.held_by) : prop.held_by;
          const cleanHeldBy = capitalizeWords(resolvedHeldBy);
          description += ` held by ${cleanHeldBy}`;
          if (prop.hand) {
            description += ` in their ${prop.hand} hand`;
          }
        }

        if (prop.on) {
          if (prop.held_by) description += ` and resting`;

          const owner = prop.held_by ? '' : getOwnerString(prop.id, prop.on);

          let placementDetail = '';
          if (prop.on.toLowerCase().includes('table') && prop.offset_local && Array.isArray(prop.offset_local)) {
            placementDetail = getTablePlacementDetail(prop.offset_local);
          }


          const onBase = prop.on.split('.')[0];
          if (placementDetail) {
            description += ` on the table${placementDetail}`;
          } else if (prop.on.includes('.surface') || prop.on.includes('.top')) {
            description += ` on top of ${formatFurnitureName(onBase)}${owner}`;
          } else {
            description += ` on ${formatFurnitureName(onBase)}${owner}`;
          }
        }

        if (description !== `${formattedProp} ${getVerb(formattedProp)}`) {
          lines.push(description);
        }
      });
    }

    if (lines.length === 0) return '';
    // Omit spatialMapStr — listing all furniture in the scene ("Table:
    // left side. Bar counter: right side.") confuses the AI model about
    // which table or counter is relevant. The prop placement lines
    // already specify the exact position relative to visible figures.
    return `[PROPS_FIXED] ${lines.join('. ')}${lines.length > 0 ? '.' : ''}`;
  }

  /**
   * Determine which wall of the standing set is visible behind/around
   * the subject in the rendered frame.
   *
   * The Blender camera yaw (°CW from +Y) directly encodes the compass
   * direction the camera faces:
   *   yaw ≈   0° → camera faces +Y → sees the North wall
   *   yaw ≈  90° → camera faces +X → sees the East wall
   *   yaw ≈ 180° → camera faces -Y → sees the South wall
   *   yaw ≈ 270° → camera faces -X → sees the West wall
   *
   * This is correct for ALL camera types (WS, MS, MCU, CU, OTS, INSERT).
   * A CU on an actor is positioned on the opposite side of the actor
   * from the wall it sees — but the yaw already reflects that. E.g. a
   * CU aimed at Actor B (sitting south) has the camera north of B,
   * pointing south (yaw ≈ 180°), and the background visible behind B
   * is indeed the south wall.
   *
   * Returns a cardinal direction string ("north", "south", "east", "west")
   * for direct lookup into wall_features / wall_anchors.
   */
  private computeBackgroundDirection(shot: MovieShot, scene: MovieScene): string[] {
    if (!scene.scene_bible?.cast) return [];

    if (shot.camera && typeof shot.camera.yaw_angle_degrees === 'number') {
      // In Blender camera space:
      // yaw = 0deg (or 360deg) -> Camera looks SOUTH (-Y axis)
      // yaw = 90deg -> Camera looks WEST (-X axis)
      // yaw = 180deg -> Camera looks NORTH (+Y axis)
      // yaw = 270deg -> Camera looks EAST (+X axis)
      const yaw = ((shot.camera.yaw_angle_degrees % 360) + 360) % 360;
      const CORNER_THRESHOLD = 15;

      // Check corner boundaries first
      const boundaries: [number, string, string][] = [
        [45, 'south', 'west'],
        [135, 'west', 'north'],
        [225, 'north', 'east'],
        [315, 'east', 'south'],
      ];
      for (const [boundary, wallA, wallB] of boundaries) {
        const dist = Math.min(Math.abs(yaw - boundary), 360 - Math.abs(yaw - boundary));
        if (dist <= CORNER_THRESHOLD) return [wallA, wallB];
      }

      // Pure cardinal
      if (yaw >= 315 || yaw < 45) return ['south'];
      if (yaw >= 45 && yaw < 135) return ['west'];
      if (yaw >= 135 && yaw < 225) return ['north'];
      if (yaw >= 225 && yaw < 315) return ['east'];
    }

    return [];
  }

  private prepareSceneContinuity(scene: MovieScene, sequence: MovieSequence, options?: { noBlockingDiagrams?: boolean }): { fixedContinuityBlock: string, labeledImages: Record<string, Buffer>, imageDescriptions: string[], mapping: Map<string, string> } {
    const { mapping, labeledImages, imageDescriptions } = this.getLabeledImageMapping(null as any, scene, sequence);

    if (!scene.scene_bible) return { fixedContinuityBlock: scene.situational_setup, labeledImages, imageDescriptions, mapping };

    const legacyMap: any = { north: 'back', east: 'right', south: 'front', west: 'left' };
    const visibleAnchors = Object.entries(scene.scene_bible.wall_anchors)
      .map(([dir, anchors]: [string, any]) => {
        const outDir = legacyMap[dir] || dir;
        return { dir: outDir, text: `${outDir}: ${anchors.join(', ')}` };
      })
      .filter(obj => obj.dir !== 'front')
      .map(obj => obj.text)
      .join('. ');

    const lightingTokens = scene.scene_bible.lighting ?
      `[LIGHTING] key: ${scene.scene_bible.lighting.key_direction}, ${scene.scene_bible.lighting.key_kelvin}K. fill: ${scene.scene_bible.lighting.fill_kelvin}K. contrast: ${scene.scene_bible.lighting.contrast_ratio}. palette: ${scene.scene_bible.lighting.palette}. film: ${scene.scene_bible.lighting.film_emulation}.` : '';

    const castFixed = scene.scene_bible.cast.map((c: any) => {
      const charLabel = mapping.get(`CHARACTER_${c.id}`) || `REFERENCE CHARACTER_${c.id}`;
      const cleanWardrobe = c.wardrobe ? c.wardrobe.trim().replace(/\.$/, '') : 'Standard';
      const humanPosture = c.posture ? c.posture.replace(/_/g, ' ') : 'neutral';
      return `- ${c.id} (Ref: ${charLabel}, Wardrobe: ${cleanWardrobe}, Posture: ${humanPosture})`;
    }).join('. ');

    const fixedContinuityBlock = `
GLOBAL STYLE & COLOR PALETTE: ${sequence.metadata.global_style}

[SET_FIXED] ${scene.scene_bible.loc_tag}.

${lightingTokens}

[CAST_FIXED] ${castFixed}
STRICT REQUIREMENT: Maintain each character's race, age, hairstyle, face shape, clothing color.

[PROTECTION] Do not move any wall assignment, prop ownership, or wardrobe.
Use character references for consistent identity.
    `.trim();

    return { fixedContinuityBlock, labeledImages, imageDescriptions, mapping };
  }

  private getCharacterPoseInstruction(shot: MovieShot, charId: string, facingOverride?: string): string {
    const subjectFacing = facingOverride || shot.derived?.subject_facing || '';
    const shotType = shot.camera?.shot_type?.toLowerCase() || '';

    // Mapping logic based on character sheet template
    // Row 1 (full body): Pos 1=front, 2=left profile, 3=right profile, 4=back
    // Row 2 (head): Pos 1=front portrait, 2=left profile portrait, 3=right profile portrait
    const isPortrait = shotType.includes('close') || shotType.includes('cu') || shotType.includes('portrait');
    const row = isPortrait ? 2 : 1;

    let position = 1; // Default front
    const f = subjectFacing.toLowerCase();
    if (f.includes('screen-right') || f.includes('profile-right')) {
      position = 2; // Character faces right -> We see their Left Profile
    } else if (f.includes('screen-left') || f.includes('profile-left')) {
      position = 3; // Character faces left -> We see their Right Profile
    } else if (f.includes('away') || f.includes('back')) {
      position = 4; // Back
    } else {
      position = 1; // Front
    }

    // Row 2 only has 3 positions in template (no back view for portrait)
    if (row === 2 && position === 4) {
      return `Use Row 1, Position 4 for ${charId}'s pose.`;
    }

    return `Use Row ${row}, Position ${position} for ${charId}'s pose.`;
  }

  private getLabeledImageMapping(shot: MovieShot, scene: MovieScene, sequence: MovieSequence): { mapping: Map<string, string>, labeledImages: Record<string, Buffer>, imageDescriptions: string[] } {
    const mapping = new Map<string, string>();
    const labeledImages: Record<string, Buffer> = {};
    const imageDescriptions: string[] = [];
    let index = 1;

    // 1. Location Hero/Background — skipped.
    // Each shot relies on the Blender beauty image for blocking/staging;
    // the MASTER reference is no longer sent to avoid conflicting with
    // the 3D-derived camera geometry.

    // 2. Characters
    if (scene.scene_bible) {
      scene.scene_bible.cast.forEach((char: any) => {
        const resolvedId = this.resolveCharacterId(char.id, sequence) || char.id;
        const buf = this.characterBuffers.get(resolvedId);
        if (buf) {
          const label = `image ${index++}`;
          labeledImages[label] = buf;
          mapping.set(`CHARACTER_${char.id}`, label);
          mapping.set(`CHARACTER_${resolvedId}`, label);
          const cleanWardrobe = char.wardrobe ? char.wardrobe.trim().replace(/\.$/, '') : 'Standard';
          imageDescriptions.push(`${label} - Reference sheet for character ${resolvedId}. Wardrobe: ${cleanWardrobe}.`);
        }
      });
    } else {
      for (const char of sequence.characters) {
        const buf = this.characterBuffers.get(char.id);
        if (buf) {
          const label = `image ${index++}`;
          labeledImages[label] = buf;
          mapping.set(`CHARACTER_${char.id}`, label);
          const cleanWardrobe = 'Standard';
          imageDescriptions.push(`${label} - Reference sheet for character ${char.id}. Wardrobe: ${cleanWardrobe}.`);
        }
      }
    }

    // 3. Props
    if (sequence.props) {
      sequence.props.forEach(prop => {
        const propIdLower = prop.id.toLowerCase();

        // Check if the prop is relevant to the current scene/shot
        const inCast = scene.scene_bible?.cast?.some((c: any) => c.prop?.toLowerCase().includes(propIdLower));
        const inHandProps = (scene as any).relational_blocking?.hand_props?.some((p: any) => p.id?.toLowerCase().includes(propIdLower));
        const inFurniture = (scene as any).relational_blocking?.furniture?.some((p: any) => p.id?.toLowerCase().includes(propIdLower));
        const inShotDetails = shot?.visual_details?.toLowerCase().includes(propIdLower);
        const inDialogue = shot?.dialogue?.text?.toLowerCase().includes(propIdLower);
        const inSituationalSetup = scene.situational_setup?.toLowerCase().includes(propIdLower);
        const inLocation = scene.location_id?.toLowerCase().includes(propIdLower) || scene.scene_bible?.loc_tag?.toLowerCase().includes(propIdLower);

        const isRelevant = inCast || inHandProps || inFurniture || inShotDetails || inDialogue || inSituationalSetup || inLocation;

        if (!isRelevant) return;

        const buf = this.propBuffers.get(prop.id);
        if (buf) {
          const label = `image ${index++}`;
          labeledImages[label] = buf;
          mapping.set(`PROP_${prop.id}`, label);
          imageDescriptions.push(`${label} - Reference image for prop: ${prop.id}`);
        }
      });
    }

    return { mapping, labeledImages, imageDescriptions };
  }

  private prepareShotPrompt(shot: MovieShot, scene: MovieScene, sequence: MovieSequence, options?: { noBlockingDiagrams?: boolean, includeContinuity?: boolean }): string {
    const { mapping, imageDescriptions } = this.getLabeledImageMapping(shot, scene, sequence);
    // locLabel no longer used — MASTER image removed from prompt pipeline
    const attachedImagesBlock = `[ATTACHED IMAGES]\n${imageDescriptions.join('\n')}\n{{BLENDER_IMAGE_DESC}}\n`;

    const movieDir = path.join(this.outputBaseDir, sequence.movie_id, 'vault');
    const shotMeta = this.loadShotMetadataSync(movieDir, scene.scene_id, shot.shot_id);

    if (scene.scene_bible) {
      const castDetail = scene.scene_bible.cast.map((c: any) => {
        const resolvedId = this.resolveCharacterId(c.id, sequence) || c.id;
        const charLabel = mapping.get(`CHARACTER_${c.id}`) || mapping.get(`CHARACTER_${resolvedId}`) || `REFERENCE CHARACTER_${resolvedId}`;
        const cleanWardrobe = c.wardrobe ? c.wardrobe.trim().replace(/\.$/, '') : 'Standard';
        const humanPosture = this.resolveHumanPosture(c, resolvedId, shot, scene, sequence, shotMeta);
        return `- ${resolvedId} (REFERENCE ${charLabel}, Wardrobe: ${cleanWardrobe}, Posture: ${humanPosture}).`;
      }).join('\n');

      let derivedEyelines = '';
      if (shot.derived) {
        const parts = [];
        if (shot.derived.subject_screen_direction) parts.push(`screen direction: ${shot.derived.subject_screen_direction}`);
        if (shot.derived.eyeline) parts.push(`eyeline: ${shot.derived.eyeline}`);
        if (parts.length > 0) derivedEyelines = `[DERIVED] ${parts.join('. ')}.`;
      }

      const legacyMap: any = { north: 'back', east: 'right', south: 'front', west: 'left' };
      const visibleAnchors = Object.entries(scene.scene_bible.wall_anchors)
        .map(([dir, anchors]: [string, any]) => {
          const outDir = legacyMap[dir] || dir;
          return { dir: outDir, text: `${outDir}: ${anchors.join(', ')}` };
        })
        .filter(obj => obj.dir !== 'front')
        .map(obj => obj.text)
        .join('. ');

      const lightingTokens = scene.scene_bible.lighting ?
        `[LIGHTING] key: ${scene.scene_bible.lighting.key_direction}, ${scene.scene_bible.lighting.key_kelvin}K. fill: ${scene.scene_bible.lighting.fill_kelvin}K. contrast: ${scene.scene_bible.lighting.contrast_ratio}. palette: ${scene.scene_bible.lighting.palette}. film: ${scene.scene_bible.lighting.film_emulation}.` : '';



      let backgroundPerspectiveInstruction = '';
      let bgDirections: string[] = [];
      if (shotMeta?.background_anchor_paths) {
        const paths = shotMeta.background_anchor_paths;
        if (paths.dominant_wall_dir) bgDirections.push(paths.dominant_wall_dir);
        if (paths.secondary_wall_dir) bgDirections.push(paths.secondary_wall_dir);
        if (paths.tertiary_wall_dir) bgDirections.push(paths.tertiary_wall_dir);
      } else {
        bgDirections = this.computeBackgroundDirection(shot, scene);
      }

      if (bgDirections.length > 0 && scene.scene_bible.wall_anchors) {
        const relMap: Record<string, string> = { north: 'back', east: 'right', south: 'front', west: 'left' };
        const leftRightFeatures: { pos: string, text: string }[] = [];

        if (bgDirections.length === 1) {
          const bgDirection = bgDirections[0];
          let wallFeatures = scene.scene_bible.wall_anchors[bgDirection as keyof typeof scene.scene_bible.wall_anchors] || scene.scene_bible.wall_anchors[relMap[bgDirection] as keyof typeof scene.scene_bible.wall_anchors];
          if (wallFeatures && wallFeatures.length > 0) {
            leftRightFeatures.push({ pos: 'background', text: this.cleanWallFeatures(wallFeatures) });
          }
        } else if (bgDirections.length === 2) {
          const dirA = bgDirections[0];
          const dirB = bgDirections[1];
          const isLeftOf = (a: string, b: string) => {
            if (a === 'north' && b === 'east') return true;
            if (a === 'east' && b === 'south') return true;
            if (a === 'south' && b === 'west') return true;
            if (a === 'west' && b === 'north') return true;
            return false;
          };

          let leftDir = dirA;
          let rightDir = dirB;
          if (!isLeftOf(dirA, dirB)) {
            leftDir = dirB;
            rightDir = dirA;
          }

          let leftFeatures = scene.scene_bible.wall_anchors[leftDir as keyof typeof scene.scene_bible.wall_anchors] || scene.scene_bible.wall_anchors[relMap[leftDir] as keyof typeof scene.scene_bible.wall_anchors];
          let rightFeatures = scene.scene_bible.wall_anchors[rightDir as keyof typeof scene.scene_bible.wall_anchors] || scene.scene_bible.wall_anchors[relMap[rightDir] as keyof typeof scene.scene_bible.wall_anchors];

          if (leftFeatures && leftFeatures.length > 0) {
            leftRightFeatures.push({ pos: 'left side of the background', text: this.cleanWallFeatures(leftFeatures) });
          }
          if (rightFeatures && rightFeatures.length > 0) {
            leftRightFeatures.push({ pos: 'right side of the background', text: this.cleanWallFeatures(rightFeatures) });
          }
        } else if (bgDirections.length === 3) {
          const dirA = bgDirections[0]; // dominant/center
          const dirB = bgDirections[1];
          const dirC = bgDirections[2];

          const cardinals = ['north', 'east', 'south', 'west'];
          const idxA = cardinals.indexOf(dirA);
          const leftDir = idxA !== -1 ? cardinals[(idxA + 3) % 4] : dirB;
          const rightDir = idxA !== -1 ? cardinals[(idxA + 1) % 4] : dirC;

          const centerFeatures = scene.scene_bible.wall_anchors[dirA as keyof typeof scene.scene_bible.wall_anchors] || scene.scene_bible.wall_anchors[relMap[dirA] as keyof typeof scene.scene_bible.wall_anchors];
          const leftFeatures = scene.scene_bible.wall_anchors[leftDir as keyof typeof scene.scene_bible.wall_anchors] || scene.scene_bible.wall_anchors[relMap[leftDir] as keyof typeof scene.scene_bible.wall_anchors];
          const rightFeatures = scene.scene_bible.wall_anchors[rightDir as keyof typeof scene.scene_bible.wall_anchors] || scene.scene_bible.wall_anchors[relMap[rightDir] as keyof typeof scene.scene_bible.wall_anchors];

          if (leftFeatures && leftFeatures.length > 0) {
            leftRightFeatures.push({ pos: 'left side of the background', text: this.cleanWallFeatures(leftFeatures) });
          }
          if (centerFeatures && centerFeatures.length > 0) {
            leftRightFeatures.push({ pos: 'center of the background', text: this.cleanWallFeatures(centerFeatures) });
          }
          if (rightFeatures && rightFeatures.length > 0) {
            leftRightFeatures.push({ pos: 'right side of the background', text: this.cleanWallFeatures(rightFeatures) });
          }
        }

        if (leftRightFeatures.length > 0) {
          const parts = leftRightFeatures.map(f => `${f.pos}: ${f.text}`);
          backgroundPerspectiveInstruction = `\n[BACKGROUND PERSPECTIVE] featuring: ${parts.join('; ')}.`;
        }
      }

      // Standing set environment context (set during pre-production)
      let standingSetPromptBlock = '';
      const standingSetId = scene.standing_set_id;
      const standingSetDesc = scene.standing_set_description;
      if (standingSetId && standingSetDesc) {
        standingSetPromptBlock = `\n[STANDING SET] Location: "${standingSetId}". ${standingSetDesc}`;
      }

      const hasCharacters = !!(scene.scene_bible && scene.scene_bible.cast && scene.scene_bible.cast.length > 0);

      let castFixedSection = '';
      if (hasCharacters) {
        castFixedSection = `\n[CAST_FIXED]\n${castDetail}\nSTRICT REQUIREMENT: Maintain each character's race, age, hairstyle, face shape, clothing color.`;
      }

      const continuityBlock = options?.includeContinuity ? `
[INSTRUCTIONS]
Redraw the scene in the camera reference BLENDER_BEAUTY as a photorealistic 16x9 cinematic production frame. Convert the abstract shapes into real-world materials. Replace the current flat lighting with cinematic lighting. Preserve the exact arrangement and composition of the original low-poly objects.
    
[SET_FIXED] ${scene.scene_bible.loc_tag}.
${backgroundPerspectiveInstruction}
${standingSetPromptBlock}

${lightingTokens}
${castFixedSection}
${derivedEyelines}` : `${castDetail}\n${derivedEyelines}${backgroundPerspectiveInstruction}${standingSetPromptBlock}`;

      let strictRequirements = '';
      if (hasCharacters) {
        strictRequirements = `STRICT REQUIREMENT: Maintain strict facial and wardrobe consistency using the character references.
STRICT REQUIREMENT: NEVER duplicate characters. A character can only appear once in the image.
STRICT REQUIREMENT: Only place props explicitly listed in [PROPS_FIXED] for the characters. Do NOT add extra items (candles, plates, glasses, cutlery, napkins, etc.) unless they are specifically mentioned.`;
      } else {
        strictRequirements = `STRICT REQUIREMENT: Only place props and items explicitly described in the [SHOT_DELTA] and visual details. Do NOT add extra unmentioned items (candles, plates, glasses, cutlery, napkins, etc.).`;
      }

      // Determine off-screen characters and their variants
      const offScreenVariants = new Map<string, 'male' | 'female'>();
      const onScreenVariants = new Set<string>();

      const getVariants = (id: string): string[] => {
        const clean = id.replace(/_/g, ' ').toLowerCase().trim();
        const parts = clean.split(/\s+/);
        const variants: string[] = [clean];

        const titles = new Set(['dr', 'mr', 'ms', 'mrs', 'attorney', 'district', 'judge', 'the', 'lawyer', 'clerk', 'bailiff']);
        const remaining = parts.filter(p => !titles.has(p));

        if (remaining.length > 0) {
          const cleanNoTitles = remaining.join(' ');
          if (cleanNoTitles !== clean) {
            variants.push(cleanNoTitles);
          }
          variants.push(remaining[0]);
          if (remaining.length > 1) {
            variants.push(remaining[remaining.length - 1]);
          }
          const filteredTitles = parts.filter(p => titles.has(p));
          if (filteredTitles.length > 0) {
            variants.push(filteredTitles.join(' ') + ' ' + remaining[remaining.length - 1]);
          }
        }
        return Array.from(new Set(variants)).filter(v => v.length > 1);
      };

      if (shotMeta && scene.scene_bible?.cast) {
        const inFrameIds = new Set<string>();
        if (shotMeta && shotMeta.characters_in_frame) {
          for (const entry of shotMeta.characters_in_frame) {
            const resolvedId = this.resolveCharacterId(entry.character_id, sequence) || entry.character_id;
            inFrameIds.add(entry.character_id.toUpperCase());
            inFrameIds.add(resolvedId.toUpperCase());
          }
        }

        for (const castMember of scene.scene_bible.cast) {
          const resolvedCastId = this.resolveCharacterId(castMember.id, sequence) || castMember.id;
          const isOffScreen = !inFrameIds.has(castMember.id.toUpperCase()) && !inFrameIds.has(resolvedCastId.toUpperCase());

          // Determine gender for this cast member
          const charInSequence = sequence.characters.find(c => c.id.toUpperCase() === castMember.id.toUpperCase() || c.id.toUpperCase() === resolvedCastId.toUpperCase());
          const dnaPrompt = charInSequence?.dna_prompt || '';

          let gender: 'male' | 'female' = 'male';
          const femaleWords = ['female', 'woman', 'girl', 'she', 'her', 'hers', 'wardrobe: dress', 'skirt', 'blazer'];
          const maleWords = ['male', 'man', 'boy', 'he', 'him', 'his', 'suit', 'tuxedo'];
          const idLower = castMember.id.toLowerCase() + ' ' + resolvedCastId.toLowerCase();
          const dnaLower = dnaPrompt.toLowerCase();

          if (idLower.includes('eleanor') || idLower.includes('margaret') || idLower.includes('vane') || idLower.includes('woman') || idLower.includes('female')) {
            gender = 'female';
          } else if (idLower.includes('arthur') || idLower.includes('arlo') || idLower.includes('leo') || idLower.includes('pendleton') || idLower.includes('finch') || idLower.includes('man') || idLower.includes('male')) {
            gender = 'male';
          } else {
            let femaleScore = 0;
            let maleScore = 0;
            for (const w of femaleWords) {
              if (dnaLower.includes(w)) femaleScore++;
            }
            for (const w of maleWords) {
              if (dnaLower.includes(w)) maleScore++;
            }
            gender = femaleScore >= maleScore ? 'female' : 'male';
          }

          const memberVariants = [
            ...getVariants(castMember.id),
            ...getVariants(resolvedCastId)
          ];

          for (const variant of memberVariants) {
            if (isOffScreen) {
              offScreenVariants.set(variant, gender);
            } else {
              onScreenVariants.add(variant);
            }
          }
        }

        // Remove ambiguous variants (any variant that is shared with an on-screen character)
        for (const variant of onScreenVariants) {
          offScreenVariants.delete(variant);
        }
      }

      const sanitizedDetails = this.sanitizeVisualDetailsForOffScreenCharacters(shot.visual_details, offScreenVariants);

      return `
${attachedImagesBlock}

${continuityBlock}

[SHOT_DELTA] ${sanitizedDetails}
${strictRequirements}
      `.trim();
    } else {
      const bestMatchKey = this.findBestShotTypeMatch(shot.camera.shot_type);
      const shotTypeDescription = bestMatchKey ? this.shotTypeDescriptionMap.get(bestMatchKey) : null;

      let subjectId = shot.dialogue?.speaker_id;
      if (!subjectId) {
        const mentionedChar = sequence.characters.find(c => shot.visual_details.toLowerCase().includes(c.id.toLowerCase()));
        subjectId = mentionedChar ? mentionedChar.id : (sequence.characters.length === 1 ? sequence.characters[0].id : 'the character');
      }
      const poseInstruction = this.getCharacterPoseInstruction(shot, subjectId);
      const charLabel = mapping.get(`CHARACTER_${subjectId}`) || 'REFERENCE CHARACTER_SHEETS';

      return `${attachedImagesBlock}
Create a high-fidelity cinematic production frame for the movie "${sequence.metadata.title}". 
        STRICT REQUIREMENT: The characters MUST match the provided ${charLabel} exactly.
        STRICT REQUIREMENT: NEVER duplicate characters. A character can only appear once in the image.
        STRICT REQUIREMENT: The props MUST match the provided REFERENCE PROP_REFERENCES exactly. 
        ${shotTypeDescription ? `SHOT TYPE DEFINITION: ${shotTypeDescription}. Adhere to this framing exactly.` : ''}
        POSE REQUIREMENT: ${poseInstruction}
        Shot Look: ${deriveCinematicLook(shot.camera)}. 
        Shot Action: ${shot.visual_details}. 
        Camera: ${shot.camera.shot_type}, ${shot.camera.focal_length_mm}mm, ${shot.camera.aperture}. 
        NO TEXT in the final image.`.trim();
    }
  }

  private prepareShotLabeledImages(shot: MovieShot, scene: MovieScene, sequence: MovieSequence, options?: { noBlockingDiagrams?: boolean }): Record<string, Buffer> {
    const { labeledImages } = this.getLabeledImageMapping(shot, scene, sequence);

    // Add non-indexed references if they exist
    if (!scene.scene_bible) {
      const bestMatchKey = this.findBestShotTypeMatch(shot.camera.shot_type);
      const shotTypeRefBuffer = bestMatchKey ? this.shotTypeBuffers.get(bestMatchKey) : null;
      if (shotTypeRefBuffer) labeledImages['shot_type_reference'] = shotTypeRefBuffer;
    }

    return labeledImages;
  }

  private resolveCharacterId(castId: string, sequence: MovieSequence): string | null {
    const cleanWords = (s: string) => s.toLowerCase().replace(/[^a-z0-9\s_]/g, '').replace(/_/g, ' ').split(/\s+/).filter(Boolean);
    const castWords = cleanWords(castId);

    for (const char of sequence.characters) {
      const seqWords = cleanWords(char.id);
      const match = castWords.every(cw => seqWords.some(sw => sw.includes(cw) || cw.includes(sw)));
      if (match) return char.id;
    }
    return null;
  }

  private capitalizeWords(s: string): string {
    return s.split(/\s+/).map(w => w.charAt(0).toUpperCase() + w.slice(1).toLowerCase()).join(' ');
  }

  private cleanWallFeatures(raw: any): string {
    const rawDesc = Array.isArray(raw) ? raw.join(', ') : (raw || '');

    // Fallback zone cleanup
    let processed = rawDesc;
    if (processed.includes('_zone')) {
      const zoneCleanups: Record<string, string> = {
        judge_bench_zone: "elevated judge's bench",
        witness_stand_zone: "witness stand partition",
        lectern_zone: "lectern pod",
        defense_lawyer_zone: "defense counsel table",
        defense_defendant_zone: "defense counsel table",
        defense_table_zone: "defense counsel table",
        prosecution_table_zone: "prosecution counsel table",
        jury_front_zone: "jury box",
        jury_back_zone: "jury box",
        gallery_front_zone: "gallery seating pews",
        well_pacing_zone: "courtroom well floor",
        public_entry_zone: "public entrance doors",
        chambers_door_zone: "chambers door",
        door_entry_zone: "entrance doorway",
        customer_at_register_zone: "checkout register",
        barista_at_register_zone: "espresso bar and checkout counter",
        customer_at_handoff_zone: "beverage pickup hand-off plane",
        barista_at_espresso_zone: "espresso crafting area",
        at_communal_table_zone: "large communal freelancer table",
        at_armchair_zone: "cozy armchair seating area",
        at_2seater_zone: "intimate small table with two chairs",
        at_window_bar_zone: "window seating counter with high stools",
        clerk_at_counter_zone: "service checkout counter",
        at_storage_door_zone: "storage door back-of-house access",
        browsing_W_aisle_zone: "retail shelving aisle",
        browsing_central_aisle_zone: "central shopping aisle",
        browsing_E_aisle_zone: "retail shelving aisle",
        at_freezer_zone: "chest ice cream freezer",
        at_fridge_zone: "beverage cooler refrigerator wall"
      };

      for (const [zone, clean] of Object.entries(zoneCleanups)) {
        processed = processed.replace(new RegExp(zone, 'g'), clean);
      }

      // Clean any other lingering _zone strings
      processed = processed.replace(/(\w+)_zone/g, (match: string, p1: string) => {
        return p1.replace(/_/g, ' ') + ' area';
      });
    }

    const desc = processed
      .replace(/\b(east|west|north|south)\s+of\b/gi, 'next to')
      .replace(/\b(north|south|east|west)ern\b/gi, '')
      .replace(/\b(north|south|east|west)\b/gi, '')
      .replace(/\b(NE|NW|SE|SW)\b/gi, 'side')
      .replace(/\s+/g, ' ')
      .replace(/,\s*,/g, ',')
      .replace(/\(\s*side\s*\)/gi, '')
      .trim();
    if (desc.toLowerCase() === 'solid') {
      return 'solid wall';
    }
    return desc;
  }

  /**
   * Build a [CHARACTER IDENTITY MAP] prompt block from Blender's
   * characters_in_frame metadata. Provides explicit per-region per-character
   * directives so the image model knows exactly which character belongs on
   * which side of the frame, preventing identity swaps.
   *
   * Also lists off-screen cast members with an explicit NOT VISIBLE directive
   * so the AI doesn't invent them from the [CAST_FIXED] block.
   */
  private buildCharacterIdentityBlock(
    charactersInFrame: Array<{
      character_id: string;
      actor_role: string;
      role_in_shot: string;
      screen_side: string;
      facing_camera: boolean;
      mannequin_color?: string;
    }>,
    scene: MovieScene,
    sequence: MovieSequence,
    mapping: Map<string, string>,
    cameraType?: string,
    shotVisualDetails?: string
  ): string {
    if (!charactersInFrame || charactersInFrame.length === 0) return '';

    const filteredFrame = charactersInFrame;

    const lines: string[] = [];
    const inFrameIds = new Set<string>();
    const offScreenIds: string[] = [];

    for (const entry of filteredFrame) {
      const resolvedId = this.resolveCharacterId(entry.character_id, sequence) || entry.character_id;
      inFrameIds.add(entry.character_id);
      inFrameIds.add(resolvedId);

      const charLabel = mapping.get(`CHARACTER_${entry.character_id}`) || mapping.get(`CHARACTER_${resolvedId}`) || `character reference ${resolvedId}`;

      // Look up wardrobe from scene bible or sequence characters
      let wardrobe = 'Standard';
      if (scene.scene_bible) {
        const castMember = scene.scene_bible.cast.find((c: any) => c.id === entry.character_id || c.id === resolvedId);
        if (castMember?.wardrobe) {
          wardrobe = castMember.wardrobe.trim().replace(/\.$/, '');
        }
      } else {
        const seqChar = sequence.characters.find(c => c.id === entry.character_id || c.id === resolvedId);
        if (seqChar && (seqChar as any).wardrobe) {
          wardrobe = (seqChar as any).wardrobe.trim().replace(/\.$/, '');
        }
      }

      const facingDesc = entry.facing_camera ? 'facing camera' : 'back to camera';
      const roleDesc = entry.role_in_shot === 'ots_foreground'
        ? 'foreground shoulder, out of focus'
        : entry.role_in_shot === 'ensemble'
          ? 'visible in scene'
          : 'subject, in focus';

      const colorRef = entry.mannequin_color ? ` (${entry.mannequin_color.toUpperCase()} human figure in the reference)` : '';

      lines.push(
        `- ${(entry.screen_side || 'center').toUpperCase()} side of frame (${roleDesc}, ${facingDesc}): ` +
        `${resolvedId}${colorRef}. Use ${charLabel}. Wardrobe: ${wardrobe}.`
      );
    }

    // Add explicit OFF-SCREEN entries for cast members not in frame.
    if (scene.scene_bible?.cast) {
      for (const castMember of scene.scene_bible.cast) {
        const resolvedCastId = this.resolveCharacterId(castMember.id, sequence) || castMember.id;
        if (!inFrameIds.has(castMember.id) && !inFrameIds.has(resolvedCastId)) {
          offScreenIds.push(resolvedCastId);
        }
      }
    }

    let block = `[CHARACTER IDENTITY MAP]\n` +
      `Each colored human figure placeholder in the reference corresponds to a specific character. ` +
      `Match each character to their exact screen position:\n` +
      lines.join('\n');

    // Eyeline directive for tight shots (CU/MCU) with a single visible character.
    const tightShotTypes = ['CU', 'MCU', 'ECU'];
    const isTightShot = cameraType && tightShotTypes.includes(cameraType);
    const visibleFacing = filteredFrame.filter(c => c.facing_camera && c.role_in_shot === 'subject');
    if (isTightShot && visibleFacing.length === 1 && offScreenIds.length > 0) {
      const gazeKeywords = /\b(look(?:s|ing)?\s+(?:down|away|up|at\s+\w+)|eyes?\s+(?:downcast|downward|closed|averted)|gaze[sd]?\s+(?:down|away|up)|staring\s+(?:at|down|away)|glances?\s+(?:down|away|up))/i;
      const hasExplicitGaze = shotVisualDetails && gazeKeywords.test(shotVisualDetails);
      if (!hasExplicitGaze) {
        const subjectResolvedId = this.resolveCharacterId(visibleFacing[0].character_id, sequence) || visibleFacing[0].character_id;
        block += `\n\n[EYELINE DIRECTION]\n` +
          `${subjectResolvedId} must look directly towards the camera lens (at the off-screen ${offScreenIds.join('/')} sitting across from them). ` +
          `Maintain steady, deliberate eye contact with the camera throughout the shot.`;
      }
    }

    return block;
  }

  /**
   * Build a structured video prompt for Veo that mirrors the image prompt format,
   * without image references (Veo uses the input frame instead).
   * When mannequinEdit is true, the reference frame has already been edited to replace
   * colored mannequins with photorealistic characters, so mannequin color references are omitted.
   */
  private prepareVeoVideoPrompt(shot: MovieShot, scene: MovieScene, sequence: MovieSequence, mannequinEdit?: boolean, videoModel?: VideoModel | string): string {
    const sections: string[] = [];
    const movieDir = path.join(this.outputBaseDir, sequence.movie_id, 'vault');
    const shotMeta = this.loadShotMetadataSync(movieDir, scene.scene_id, shot.shot_id);

    const isMiniMax = videoModel && (videoModel === VideoModel.MINIMAX_H3 || isMiniMaxH3Model(videoModel as VideoModel) || videoModel === 'minimax-h3');
    const isLTX25 = videoModel && (videoModel === VideoModel.LTX_2_5 || isLTX25Model(videoModel as VideoModel) || videoModel === 'ltx-2.5');

    // [INSTRUCTIONS]
    if (isMiniMax) {
      const durationStr = (shot.target_duration_seconds || 5).toFixed(2);
      sections.push(`How the reference pictures align with the target video — Picture 1 aligns with the 0.00-second mark of the target video; Picture 2 aligns with the ${durationStr}-second mark of the target video.\n\n[INSTRUCTIONS]\nCreate a 16x9 high-fidelity cinematic production video clip.`);
    } else if (isLTX25) {
      sections.push(`Use the provided start image as the first frame and the provided end image as the final frame anchor.\n\n[INSTRUCTIONS]\nCreate a 16x9 high-fidelity cinematic production video clip.`);
    } else {
      sections.push('Image 1 (first photo): camera reference image for location and characters\n\n[INSTRUCTIONS]\nCreate a 16x9 high-fidelity cinematic production video clip.');
    }

    // [SET_FIXED]
    /*
    if (scene.scene_bible) {
      sections.push(`[SET_FIXED] ${scene.scene_bible.loc_tag}.`);
    }
    */

    // [BACKGROUND PERSPECTIVE]
    /*
    const bgDirections = this.computeBackgroundDirection(shot, scene);
    if (bgDirections.length > 0 && scene.scene_bible?.wall_anchors) {
      const relMap: Record<string, string> = { north: 'back', east: 'right', south: 'front', west: 'left' };
      const leftRightFeatures: { pos: string, text: string }[] = [];

      if (bgDirections.length === 1) {
        const bgDirection = bgDirections[0];
        const wallFeatures = scene.scene_bible.wall_anchors[bgDirection as keyof typeof scene.scene_bible.wall_anchors] || scene.scene_bible.wall_anchors[relMap[bgDirection] as keyof typeof scene.scene_bible.wall_anchors];
        if (wallFeatures && wallFeatures.length > 0) {
          leftRightFeatures.push({ pos: 'background', text: this.cleanWallFeatures(wallFeatures) });
        }
      } else if (bgDirections.length === 2) {
        const dirA = bgDirections[0];
        const dirB = bgDirections[1];
        const isLeftOf = (a: string, b: string) => {
          if (a === 'north' && b === 'east') return true;
          if (a === 'east' && b === 'south') return true;
          if (a === 'south' && b === 'west') return true;
          if (a === 'west' && b === 'north') return true;
          return false;
        };
        let leftDir = dirA;
        let rightDir = dirB;
        if (!isLeftOf(dirA, dirB)) { leftDir = dirB; rightDir = dirA; }

        const leftFeatures = scene.scene_bible.wall_anchors[leftDir as keyof typeof scene.scene_bible.wall_anchors] || scene.scene_bible.wall_anchors[relMap[leftDir] as keyof typeof scene.scene_bible.wall_anchors];
        const rightFeatures = scene.scene_bible.wall_anchors[rightDir as keyof typeof scene.scene_bible.wall_anchors] || scene.scene_bible.wall_anchors[relMap[rightDir] as keyof typeof scene.scene_bible.wall_anchors];
        if (leftFeatures && leftFeatures.length > 0) leftRightFeatures.push({ pos: 'left side of the background', text: this.cleanWallFeatures(leftFeatures) });
        if (rightFeatures && rightFeatures.length > 0) leftRightFeatures.push({ pos: 'right side of the background', text: this.cleanWallFeatures(rightFeatures) });
      }

      if (leftRightFeatures.length > 0) {
        const parts = leftRightFeatures.map(f => `${f.pos}: ${f.text}`);
        sections.push(`[BACKGROUND PERSPECTIVE] featuring: ${parts.join('; ')}.`);
      }
    }
    */

    // [STANDING SET]
    /*
    const standingSetId = scene.standing_set_id;
    const standingSetDesc = scene.standing_set_description;
    if (standingSetId && standingSetDesc) {
      sections.push(`[STANDING SET] Location: "${standingSetId}". ${standingSetDesc}`);
    }
    */

    // [LIGHTING]
    if (scene.scene_bible?.lighting) {
      const l = scene.scene_bible.lighting;
      sections.push(`[LIGHTING] key: ${l.key_direction}, ${l.key_kelvin}K. fill: ${l.fill_kelvin}K. contrast: ${l.contrast_ratio}. palette: ${l.palette}. film: ${l.film_emulation}.`);
    }

    // [CAST_FIXED] — only characters visible in this shot
    if (scene.scene_bible) {
      // Build set of in-frame character IDs from Blender per-shot metadata
      const inFrameIds = new Set<string>();
      if (shotMeta?.characters_in_frame?.length > 0) {
        for (const entry of shotMeta.characters_in_frame) {
          inFrameIds.add(entry.character_id);
          const resolved = this.resolveCharacterId(entry.character_id, sequence);
          if (resolved) inFrameIds.add(resolved);
        }
      }

      const visibleCast = inFrameIds.size > 0
        ? scene.scene_bible.cast.filter((c: any) => {
          const resolvedId = this.resolveCharacterId(c.id, sequence) || c.id;
          return inFrameIds.has(c.id) || inFrameIds.has(resolvedId);
        })
        : scene.scene_bible.cast; // Fallback: no Blender metadata available

      if (visibleCast.length > 0) {
        const castLines = visibleCast.map((c: any) => {
          const resolvedId = this.resolveCharacterId(c.id, sequence) || c.id;
          const cleanWardrobe = this.resolveWardrobe(c, sequence.characters?.find(sc => sc.id === resolvedId || sc.id === c.id));
          const humanPosture = this.resolveHumanPosture(c, resolvedId, shot, scene, sequence, shotMeta);
          return `- ${c.id} (Wardrobe: ${cleanWardrobe}, Posture: ${humanPosture}).`;
        }).join('\n');
        sections.push(`[CAST_FIXED]\n${castLines}\nSTRICT REQUIREMENT: Maintain each character's race, age, hairstyle, face shape, clothing color.`);
      }
    }



    // [SHOT_DELTA]
    sections.push(`[SHOT_DELTA] ${shot.camera.camera_movement}. ${shot.visual_details}`);

    // [OFF-SCREEN ELEMENTS PROTECTION]
    sections.push(`[OFF-SCREEN ELEMENTS PROTECTION]
Only include characters and props that are explicitly visible in the camera reference image (for example, because the shot is a close-up or looking in a different direction).
Only include background extras that are explicitly visible in the background reference image(s).`);

    // [HANDS & ACTIONS PROTECTION]
    sections.push(`[HANDS & ACTIONS PROTECTION]\nCharacters should have their hands resting naturally and EMPTY unless the [SHOT_DELTA] explicitly describes them holding an item or performing a specific hand action. Do not make them hold props just because the props are mentioned in the scene setup. Characters must NOT touch, take off, adjust, or put on any glasses, hats, or other accessories they are wearing; if they wear glasses, they must keep them on and untouched throughout the shot.`);

    // [CHARACTER IDENTITY MAP] — reuse shotMeta (same blocking_3d metadata)
    if (shotMeta?.characters_in_frame?.length > 0) {
      const idLines: string[] = [];
      const inFrameIdsForMap = new Set<string>();
      const offScreenIds: string[] = [];

      for (const entry of shotMeta.characters_in_frame) {
        inFrameIdsForMap.add(entry.character_id);

        let wardrobe = 'Standard';
        if (scene.scene_bible) {
          const castMember = scene.scene_bible.cast.find((c: any) => c.id === entry.character_id);
          if (castMember?.wardrobe) wardrobe = castMember.wardrobe.trim().replace(/\.$/, '');
        }

        const facingDesc = entry.facing_camera ? 'facing camera' : 'back to camera';
        const roleDesc = entry.role_in_shot === 'ots_foreground'
          ? 'foreground shoulder, out of focus'
          : entry.role_in_shot === 'ensemble'
            ? 'visible in scene'
            : 'subject, in focus';

        idLines.push(`- ${(entry.screen_side || 'center').toUpperCase()} side of frame (${roleDesc}, ${facingDesc}): ${entry.character_id}. Wardrobe: ${wardrobe}.`);
      }

      if (scene.scene_bible?.cast) {
        for (const castMember of scene.scene_bible.cast) {
          if (!inFrameIdsForMap.has(castMember.id)) {
            offScreenIds.push(castMember.id);
          }
        }
      }

      sections.push(`[CHARACTER IDENTITY MAP]\nMatch each character to their exact screen position:\n${idLines.join('\n')}`);

      // Eyeline directive for tight shots (CU/MCU) with a single visible character.
      // Only add if the shot delta doesn't already specify explicit gaze direction.
      const tightShotTypes = ['CU', 'MCU', 'ECU'];
      const cameraType = shotMeta.camera_type;
      const isTightShot = cameraType && tightShotTypes.includes(cameraType);
      const visibleFacing = shotMeta.characters_in_frame.filter((c: any) => c.facing_camera && c.role_in_shot === 'subject');
      if (isTightShot && visibleFacing.length === 1 && offScreenIds.length > 0) {
        const gazeKeywords = /\b(look(?:s|ing)?\s+(?:down|away|up|at\s+\w+)|eyes?\s+(?:downcast|downward|closed|averted)|gaze[sd]?\s+(?:down|away|up)|staring\s+(?:at|down|away)|glances?\s+(?:down|away|up))/i;
        if (!gazeKeywords.test(shot.visual_details || '')) {
          sections.push(`[EYELINE DIRECTION]\n` +
            `${visibleFacing[0].character_id} must look directly towards the camera lens (at the off-screen ${offScreenIds.join('/')} sitting across from them). ` +
            `Maintain steady, deliberate eye contact with the camera throughout the shot.`);
        }
      }
    }

    // [AUDIO]
    if (this.hasSpeakableDialogue(shot)) {
      sections.push(`[AUDIO]
${shot.dialogue!.speaker_id} says: "${shot.dialogue!.text}".
STRICT REQUIREMENT: The dialogue must be spoken at a natural pace. Maintain realistic pauses between words and sentences. The pronunciation of all words should be clear. No singing.`);
    } else {
      sections.push(`[AUDIO]\nNo dialogue. There is no spoken audio in this shot.`);
    }
    sections.push(`STRICT REQUIREMENT: No ambient sounds, sound effects, music or audience laugh tracks.`);

    // Strict requirements
    sections.push('STRICT REQUIREMENT: NO TEXT. NO SUBTITLES.');
    sections.push('STRICT REQUIREMENT: NEVER duplicate characters. A character can only appear once in the video.');
    sections.push('STRICT REQUIREMENT: Avoid film emulation such as classic film stock color grading, film grain, halation, gate weave, distress or artifacts.');

    return sections.join('\n\n');
  }

  /**
   * Returns true only if the shot has dialogue with actual speakable words.
   * Filters out placeholder text like "...", "—", "(silence)", etc. that
   * would produce noise or garbage when sent to a TTS model.
   */
  private hasSpeakableDialogue(shot: MovieShot): boolean {
    if (!shot.dialogue?.text) return false;
    // Strip punctuation, whitespace, and common parenthetical stage directions
    const stripped = shot.dialogue.text
      .replace(/\(.*?\)/g, '')   // remove parentheticals like "(silence)"
      .replace(/[^\p{L}\p{N}]/gu, '') // keep only letters and digits
      .trim();
    return stripped.length > 0;
  }

  private async hasAudioStream(videoPath: string): Promise<boolean> {
    try {
      const { stdout } = await execAsync(
        `ffprobe -v error -select_streams a -show_entries stream=index -of default=nw=1:nk=1 "${videoPath}"`
      );
      return stdout.trim().length > 0;
    } catch (e) {
      console.warn(`⚠️ Failed to check audio stream for ${videoPath}:`, e);
      return false;
    }
  }

  private async processShotMedia(shot: MovieShot, scene: MovieScene, sequence: MovieSequence, buffer: Buffer, options?: { imagesOnly?: boolean, storyboard?: boolean, videoModel?: VideoModel, videoResolution?: string, videoUpscale?: number, videoUpscaler?: VideoUpscalerEngine, mannequinEdit?: boolean, skipAmbient?: boolean, videoType?: VideoType }): Promise<void> {
    const movieDir = path.join(this.outputBaseDir, sequence.movie_id);
    const shotDir = path.join(movieDir, 'vault', 'shots', scene.scene_id, shot.shot_id);
    if (!this.vaultManager) throw new Error('VaultManager not initialized');

    const baseFramePath = path.join(shotDir, 'base_frame.png');
    let baseFrameChanged = true;
    try {
      const existingBaseFrame = await fs.readFile(baseFramePath);
      if (existingBaseFrame.equals(buffer)) {
        baseFrameChanged = false;
      }
    } catch (e) {
      // File doesn't exist or cannot be read
    }

    if (baseFrameChanged) {
      console.log(`    🔄 [cache-invalidation] Base frame changed/regenerated for ${shot.shot_id}. Clearing cached video and audio paths.`);
      shot.raw_video_path = undefined;
      shot.voice_audio_path = undefined;
      shot.ambient_audio_path = undefined;
    }

    shot.base_frame_path = await this.vaultManager.saveShotAsset(scene.scene_id, shot.shot_id, 'base_frame.png', buffer);

    const activePhases = (options as any)?.phases ? (options as any).phases.split(',') : ['block', 'render', 'style', 'motion'];
    const shouldMotion = activePhases.includes('motion');

    if (options?.imagesOnly || (!shouldMotion && !options?.storyboard)) {
      console.log(`    🖼  Style Phase Only: Saved styled base frame for ${shot.shot_id}. Skipping video/audio generation.`);
      await this.saveSequence(movieDir, sequence);
      return;
    }

    if (options?.storyboard) {
      console.log(`    🎞  Storyboard Mode: Generating static video storyboard for ${shot.shot_id}`);

      // 5. Audio (Storyboard Mode)
      if (this.hasSpeakableDialogue(shot) && this.audioProvider) {
        const char = sequence.characters.find(c => c.id === shot.dialogue?.speaker_id);
        if (char?.voice_ref_wav) {
          console.log(`      🎙  Generating TTS for storyboard: ${shot.dialogue!.text.substring(0, 20)}...`);

          try {
            const tempVoicePath = await this.audioProvider.generateSpeech(shot.dialogue!.text, char.voice_ref_wav);
            const finalVoicePath = path.join(shotDir, path.basename(tempVoicePath));
            await fs.rename(tempVoicePath, finalVoicePath);
            shot.voice_audio_path = path.resolve(finalVoicePath);
            // Get duration of the generated audio
            const { stdout } = await execAsync(`ffprobe -v error -show_entries format=duration -of default=noprint_wrappers=1:nokey=1 "${shot.voice_audio_path}"`);
            const duration = parseFloat(stdout.trim());
            if (!isNaN(duration)) {
              console.log(`      ⏱  Audio duration: ${duration}s`);
              shot.target_duration_seconds = duration;
            }
          } catch (error) {
            console.warn(`      ⚠️ Failed to generate TTS or get duration: ${error}`);
          }
        }
      }

      // 5b. Ambient Audio (Storyboard Mode)
      if (this.audioProvider) {
        // Since we don't have a video yet, we might need to skip or use a dummy duration
        // For storyboard, maybe ambient isn't strictly necessary, but let's try if duration is known
        const loc = sequence.locations?.find(l => l.id === scene.location_id);
        const locDetails = loc ? loc.location_prompt : '';
        const ambientPrompt = `Natural background ambiance, room tone, and subtle foley for: ${scene.location_id}. ${locDetails}. Pure environmental sounds, no voices, no talking, no speech, no music.`;
        // We'll handle ambient generation later if needed, or pass the image to MMAudio
        // For now, let's just focus on dialogue
      }

      await this.saveSequence(movieDir, sequence);

      // 6. Assemble (Storyboard Mode)
      const finalShotPath = path.join(movieDir, 'scenes', scene.scene_id, `final_${shot.shot_id}.mp4`);

      const fileExists = async (p: string | undefined) => {
        if (!p) return false;
        try {
          await fs.access(p);
          return true;
        } catch {
          return false;
        }
      };
      const validVoicePath = await fileExists(shot.voice_audio_path) ? shot.voice_audio_path : undefined;
      const validAmbientPath = await fileExists(shot.ambient_audio_path) ? shot.ambient_audio_path : undefined;

      if (!validVoicePath && shot.voice_audio_path) {
        console.warn(`      ⚠️ Voice audio path not found: ${shot.voice_audio_path}. Assembling without voice.`);
      }

      await this.shotAssembler.assembleStoryboardShot(shot.base_frame_path!, {
        outputPath: finalShotPath,
        voiceAudioPath: validVoicePath,
        ambientAudioPath: options?.skipAmbient ? undefined : validAmbientPath,
        skipAmbient: options?.skipAmbient,
        durationSeconds: shot.target_duration_seconds || 5, // Fallback to 5s if unknown
        endFramePath: shot.end_frame_path
      });

      return;
    }

    // 4. Video Generation (LTX 2.3 / Veo 3.1, or skip if already set by Veo motion path)
    let rawVideoPath = shot.raw_video_path;
    if (!rawVideoPath) {
      if (!this.videoProvider) throw new Error('VideoProvider not configured');

      const useVeo = options?.videoModel && isVeoModel(options.videoModel);
      const useOmniFlash = options?.videoModel && isGeminiOmniModel(options.videoModel);
      const useMiniMaxH3 = options?.videoModel && isMiniMaxH3Model(options.videoModel);
      const useLTX25 = options?.videoModel && isLTX25Model(options.videoModel);

      let videoPrompt: string;
      let videoOptions: Record<string, unknown>;

      if (useVeo || useOmniFlash || options?.videoModel === VideoModel.SEEDANCE_2_0 || useMiniMaxH3 || useLTX25) {
        // Structured prompt mirroring the image prompt format
        videoPrompt = this.prepareVeoVideoPrompt(shot, scene, sequence, options?.mannequinEdit, options?.videoModel);
        if (useVeo || useMiniMaxH3 || useLTX25) {
          let lastFrameBuffer: Buffer | undefined;
          try {
            const endFramePath = path.join(movieDir, 'vault', 'shots', scene.scene_id, shot.shot_id, 'end_frame.png');
            lastFrameBuffer = await fs.readFile(endFramePath);
          } catch (err) {
            // No end frame available — video model will generate without lastFrame constraint
          }
          videoOptions = {
            outputDir: path.join(this.outputBaseDir, sequence.movie_id, 'vault', 'shots', scene.scene_id, shot.shot_id),
            lastFrame: lastFrameBuffer,
            videoType: options?.videoType,
            durationSeconds: shot.target_duration_seconds || 5,
            resolution: options?.videoResolution || '720p'
          };
        } else if (useOmniFlash) {
          videoOptions = {
            outputDir: path.join(this.outputBaseDir, sequence.movie_id, 'vault', 'shots', scene.scene_id, shot.shot_id),
            videoType: options?.videoType
          };
        } else {
          videoOptions = {
            resolution: options.videoResolution || '720p',
            duration: '10'
          };
        }
      } else {
        // LTX 2.3 via ComfyUI — existing prompt structure
        let castContext = '';
        if (scene.scene_bible) {
          const shotMeta = this.loadShotMetadataSync(movieDir, scene.scene_id, shot.shot_id);
          const castDetail = scene.scene_bible.cast.map((c: any) => {
            const resolvedId = this.resolveCharacterId(c.id, sequence) || c.id;
            const cleanWardrobe = this.resolveWardrobe(c, sequence.characters?.find(sc => sc.id === resolvedId || sc.id === c.id));
            const humanPosture = this.resolveHumanPosture(c, resolvedId, shot, scene, sequence, shotMeta);
            return `${c.id} (Wardrobe: ${cleanWardrobe}, Posture: ${humanPosture})`;
          }).join('. ');
          castContext = `Characters: ${castDetail}. `;
        }
        const motionPrompt = `${shot.camera.camera_movement}. ${shot.visual_details}.`;
        const audioPrompt = this.hasSpeakableDialogue(shot) ? `${shot.dialogue!.speaker_id} says in a ${shot.dialogue!.emotion}, clear voice: "${shot.dialogue!.text}". Pure speech, no music.` : `Natural ambient sounds. No music.`;
        videoPrompt = `Cinematic shot. ${castContext}Action: ${motionPrompt} ${audioPrompt} NO TEXT.` + (!this.hasSpeakableDialogue(shot) ? ' NO DIALOGUE.' : '');
        videoPrompt += ' STRICT REQUIREMENT: NEVER duplicate characters. A character can only appear once in the video.';
        const negativePrompt = "music, background score, singing, background noise, foley sounds, ugly, blurry, text, watermark";
        const maxFrames = 480;
        const frames = Math.min(Math.round(shot.target_duration_seconds * 24), maxFrames);
        videoOptions = { frames, negativePrompt };
      }

      if (this.promptOptimizer) {
        videoPrompt = await this.promptOptimizer.optimizeVideoPrompt(
          videoPrompt,
          options?.videoModel || VideoModel.LTX_2_3,
          {
            aspectRatio: sequence.promises?.aspect || '16:9',
            durationSeconds: shot.target_duration_seconds,
            hasStartFrame: true,
            hasEndFrame: !!shot.end_frame_path || !!(videoOptions as any)?.lastFrame,
            hasDialogue: this.hasSpeakableDialogue(shot),
            speakerId: shot.dialogue?.speaker_id,
            dialogueText: shot.dialogue?.text,
            cameraMovement: shot.camera?.camera_movement,
          }
        );
      }

      let tempVideoPath = await this.videoProvider.generateVideo(buffer, videoPrompt, videoOptions);
      const upscaleConfig = resolveVideoUpscaleConfig({
        videoUpscale: options?.videoUpscale,
        videoUpscaler: options?.videoUpscaler,
      });
      if (upscaleConfig.scale && upscaleConfig.scale > 1 && this.videoProvider.upscaleVideo) {
        const engineLabel = upscaleConfig.engine === 'relayvsr' ? 'RelayVSR x4' : `RTX Video Super Resolution ${upscaleConfig.scale}x`;
        console.log(`    🔍 Upscaling video for ${shot.shot_id} (${engineLabel} via ComfyUI)...`);
        tempVideoPath = upscaleConfig.engine === 'relayvsr'
          ? await this.videoProvider.upscaleVideo(tempVideoPath, upscaleConfig.scale, { upscaler: 'relayvsr' })
          : await this.videoProvider.upscaleVideo(tempVideoPath, upscaleConfig.scale);
      }
      const finalVideoPath = path.join(shotDir, path.basename(tempVideoPath));
      await fs.rename(tempVideoPath, finalVideoPath);
      rawVideoPath = finalVideoPath;
      shot.raw_video_path = path.resolve(rawVideoPath);
      shot.video_prompt = videoPrompt;
    } else {
      console.log(`    🎥 Video already exists (Veo), skipping local generation.`);
    }

    // 5. Audio
    const char = shot.dialogue ? sequence.characters.find(c => c.id === shot.dialogue?.speaker_id) : null;
    if (this.hasSpeakableDialogue(shot) && this.audioProvider && char?.voice_ref_wav) {
      let tempVoicePath: string;
      const videoHasAudio = await this.hasAudioStream(rawVideoPath);
      if (videoHasAudio) {
        console.log(`      🎙  Found audio stream in video. Running voice conversion (Chatterbox)...`);
        tempVoicePath = await this.audioProvider.convertVoice(rawVideoPath, char.voice_ref_wav);
      } else {
        console.log(`      🎙  No audio stream found in video. Generating speech via TTS (Kokoro)...`);
        tempVoicePath = await this.audioProvider.generateSpeech(shot.dialogue!.text, char.voice_ref_wav);
      }

      const finalVoicePath = path.join(shotDir, path.basename(tempVoicePath));
      await fs.rename(tempVoicePath, finalVoicePath);
      shot.voice_audio_path = path.resolve(finalVoicePath);
    }
    if (this.audioProvider && !options?.skipAmbient) {
      const loc = sequence.locations?.find(l => l.id === scene.location_id);
      const locDetails = loc ? loc.location_prompt : '';
      const ambientPrompt = `Natural background ambiance, room tone, and subtle foley for: ${scene.location_id}. ${locDetails}. Pure environmental sounds, no voices, no talking, no speech, no music.`;
      const tempAmbientPath = await this.audioProvider.generateAmbientAudio(
        rawVideoPath,
        ambientPrompt,
        'talking, speaking, voices, voice, speech, narration, monologue, whispering, vocal, singing'
      );
      const finalAmbientPath = path.join(shotDir, path.basename(tempAmbientPath));
      await fs.rename(tempAmbientPath, finalAmbientPath);
      shot.ambient_audio_path = path.resolve(finalAmbientPath);
    } else if (options?.skipAmbient) {
      console.log(`      🔇 Skipping ambient audio for ${shot.shot_id}`);
    }

    // 6. Assemble
    const finalShotPath = path.join(movieDir, 'scenes', scene.scene_id, `final_${shot.shot_id}.mp4`);
    await this.shotAssembler.assembleShot(rawVideoPath, {
      outputPath: finalShotPath,
      voiceAudioPath: shot.voice_audio_path,
      ambientAudioPath: options?.skipAmbient ? undefined : shot.ambient_audio_path,
      skipAmbient: options?.skipAmbient
    });

    await this.saveSequence(movieDir, sequence);
  }

  async rebuildShots(sequence: MovieSequence, options?: { skipAmbient?: boolean }): Promise<void> {
    console.log('🛠 Re-building shots from existing media files...');
    const movieDir = path.join(this.outputBaseDir, sequence.movie_id);
    for (const scene of sequence.scenes) {
      for (const shot of scene.shots) {
        if (!shot.raw_video_path) continue;
        try {
          const finalShotPath = path.join(movieDir, 'scenes', scene.scene_id, `final_${shot.shot_id}.mp4`);
          await this.shotAssembler.assembleShot(shot.raw_video_path, {
            outputPath: finalShotPath,
            voiceAudioPath: shot.voice_audio_path,
            ambientAudioPath: options?.skipAmbient ? undefined : shot.ambient_audio_path
          });
          console.log(`    ✅ Re-assembled ${shot.shot_id}`);
        } catch (error) {
          console.error(`    ❌ Failed ${shot.shot_id}:`, error);
        }
      }
    }
  }

  async postProduction(sequence: MovieSequence, options?: { storyboard?: boolean, skipAmbient?: boolean }): Promise<void> {
    console.log(`🎞 Starting Phase 5: Post-Production Assembly${options?.storyboard ? ' (Storyboard Mode)' : ''}...`);
    const movieDir = path.join(this.outputBaseDir, sequence.movie_id);
    const finalMovieName = options?.storyboard ? 'storyboard.mp4' : 'final_movie.mp4';
    const finalMoviePath = path.join(movieDir, finalMovieName);
    const shotPaths: string[] = [];
    for (const scene of sequence.scenes) {
      for (const shot of scene.shots) {
        const shotPath = path.join(movieDir, 'scenes', scene.scene_id, `final_${shot.shot_id}.mp4`);
        if (await fs.access(shotPath).then(() => true).catch(() => false)) {
          shotPaths.push(path.resolve(shotPath));
        }
      }
    }
    if (shotPaths.length === 0) return;

    // When skipAmbient is set, re-assemble all shots without ambient audio
    // before concatenating, so the entire movie is ambient-free.
    if (options?.skipAmbient) {
      await this.rebuildShots(sequence, { skipAmbient: true });
    }
    const concatFilePath = path.join(movieDir, 'concat_list.txt');
    await fs.writeFile(concatFilePath, shotPaths.map(p => `file '${p}'`).join('\n'));
    console.log(`🎬 Concatenating ${shotPaths.length} shots (re-encoding audio)...`);
    const concatCmd = `ffmpeg -f concat -safe 0 -i "${concatFilePath}" -c:v copy -c:a aac -ar 44100 -ac 2 -b:a 192k -y "${finalMoviePath}"`;
    try {
      await execAsync(concatCmd);
      console.log(`✅ Final movie saved to: ${finalMoviePath}`);
    } catch (error) {
      console.error('❌ Assembly failed:', error);
    } finally {
      await fs.unlink(concatFilePath).catch(() => { });
    }
  }

  private sanitizeVisualDetailsForOffScreenCharacters(
    visualDetails: string,
    offScreenVariants: Map<string, 'male' | 'female'>
  ): string {
    if (offScreenVariants.size === 0) return visualDetails;

    // Split visual details into sentences, keeping punctuation
    const sentences = visualDetails.match(/[^.!?]+[.!?]*/g) || [visualDetails];
    const filteredSentences: string[] = [];

    let lastFilteredGender: 'male' | 'female' | null = null;

    const malePronouns = /^(?:he|him|his)\b/i;
    const femalePronouns = /^(?:she|her|hers)\b/i;

    for (const sentence of sentences) {
      const trimmed = sentence.trim();
      const lower = trimmed.toLowerCase();

      let shouldFilter = false;
      let matchedGender: 'male' | 'female' | null = null;

      // Check if it starts with any off-screen character variant
      for (const [variant, gender] of offScreenVariants.entries()) {
        const escaped = variant.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
        // Match name directly at start, or after transition phrases
        const transitionPattern = new RegExp(`^(?:in the background|in the foreground|instantly|suddenly|then|next|meanwhile|afterwards|right after|directly|quickly|slowly|at the same time|at that moment|while doing so|while|from the table|from his seat|from her seat|seated at the table|seated|standing|at the lectern)[\\s,]*${escaped}\\b`, 'i');
        const directPattern = new RegExp(`^${escaped}\\b`, 'i');

        if (directPattern.test(lower) || transitionPattern.test(lower)) {
          shouldFilter = true;
          matchedGender = gender;
          break;
        }
      }

      // Check if it starts with a pronoun referring to the last filtered character
      if (!shouldFilter && lastFilteredGender) {
        if (lastFilteredGender === 'male' && malePronouns.test(lower)) {
          shouldFilter = true;
        } else if (lastFilteredGender === 'female' && femalePronouns.test(lower)) {
          shouldFilter = true;
        }
      }

      if (shouldFilter) {
        if (matchedGender) {
          lastFilteredGender = matchedGender;
        }
        console.log(`🧹 [orchestrator-prompt-sanitizer] Filtered off-screen character action: "${trimmed}"`);
      } else {
        filteredSentences.push(trimmed);
        lastFilteredGender = null;
      }
    }

    return filteredSentences.join(' ');
  }

  private resolveHumanPosture(
    c: any,
    resolvedId: string,
    shot: MovieShot,
    scene: MovieScene,
    sequence: MovieSequence,
    shotMeta: any
  ): string {
    const namesMatch = (nameA: string, nameB: string): boolean => {
      if (!nameA || !nameB) return false;
      const titles = new Set(['DR', 'JUDGE', 'MR', 'MRS', 'MS', 'DOCTOR', 'HONORABLE', 'DISTRICT', 'ATTORNEY', 'DA', 'DEFENDANT']);
      const norm = (s: string) => s.toUpperCase().replace(/[^A-Z0-9]/g, ' ').split(/\s+/).filter(w => w.length > 0 && !titles.has(w));
      const wa = norm(nameA);
      const wb = norm(nameB);
      if (wa.length === 0 || wb.length === 0) return false;
      if (wa.length > 1 && wb.length > 1) {
        return wa[0] === wb[0];
      }
      return wa.some(w => wb.includes(w)) || wb.some(w => wa.includes(w));
    };

    // 1. Start with scene-level default posture
    let humanPosture = c.posture ? c.posture.replace(/_/g, ' ') : 'neutral';

    // 2. Override with shot metadata characters_in_frame posture if present
    if (shotMeta?.characters_in_frame) {
      const inFrameChar = shotMeta.characters_in_frame.find(
        (cf: any) =>
          cf.character_id &&
          (namesMatch(cf.character_id, c.id) || namesMatch(cf.character_id, resolvedId))
      );
      if (inFrameChar?.posture) {
        humanPosture = inFrameChar.posture.replace(/_/g, ' ');
      }
    }

    // 3. Override with relational blocking shot actor posture if present
    const blockShot = (scene as any).relational_blocking?.shots?.find(
      (s: any) => s.shot_id === shot.shot_id
    );
    if (blockShot?.actors) {
      const overrideActor = blockShot.actors.find(
        (a: any) => a.id && namesMatch(a.id, c.id)
      );
      if (overrideActor?.posture) {
        humanPosture = overrideActor.posture.replace(/_/g, ' ');
      }
    }

    // 4. Resolve the slotId to enhance the posture description
    let slotId = '';
    if (c.id.toUpperCase().startsWith("ACTOR_")) {
      slotId = c.id.toUpperCase();
    } else if (resolvedId.toUpperCase().startsWith("ACTOR_")) {
      slotId = resolvedId.toUpperCase();
    } else {
      if (shotMeta?.slots) {
        for (const [sId, sVal] of Object.entries(shotMeta.slots)) {
          const charId = (sVal as any).character_id;
          if (
            charId &&
            (namesMatch(charId, c.id) || namesMatch(charId, resolvedId))
          ) {
            slotId = sId;
            break;
          }
        }
      }
      if (!slotId && shotMeta?.characters_in_frame) {
        const inFrameChar = shotMeta.characters_in_frame.find(
          (cf: any) =>
            cf.character_id &&
            (namesMatch(cf.character_id, c.id) || namesMatch(cf.character_id, resolvedId))
        );
        if (inFrameChar?.actor_role) {
          slotId = inFrameChar.actor_role;
        }
      }
    }

    // 5. Enhance the posture description if applicable
    const clean = humanPosture.trim().toLowerCase();
    if (
      clean === 'seated' ||
      clean === 'seated at table' ||
      clean === 'seated_at_table' ||
      clean === 'sitting' ||
      clean === 'sitting at table' ||
      clean === 'sitting_at_table'
    ) {
      const standingSetId = shotMeta?.standing_set_id || scene.standing_set_id;
      const standingSetIdLower = (standingSetId || '').toLowerCase();
      if (standingSetIdLower.includes('courtroom')) {
        if (slotId === 'ACTOR_JUDGE') {
          return "seated at the judge's bench";
        }
        if (slotId === 'ACTOR_WITNESS') {
          return "seated in the witness stand";
        }
        if (slotId === 'ACTOR_LAWYER' || slotId === 'ACTOR_DEFENDANT') {
          return "seated at the defense counsel table";
        }
        if (slotId === 'ACTOR_OPPOSING_COUNSEL') {
          return "seated at the prosecution counsel table";
        }
        if (slotId.startsWith('ACTOR_JUROR')) {
          return "seated in the jury box";
        }
      }
    }

    return humanPosture;
  }

  private resolveWardrobe(c?: any, seqChar?: any): string {
    const rawWardrobe = c?.wardrobe || seqChar?.wardrobe;
    if (rawWardrobe && rawWardrobe !== 'standard attire' && rawWardrobe !== 'Standard') {
      return rawWardrobe.trim().replace(/\.$/, '');
    }
    const dna = c?.dna || c?.dna_prompt || seqChar?.dna_prompt;
    if (dna) {
      const match = dna.match(/\b(?:wearing|wears|dressed in|clad in)\s+([^.;\n]+)/i);
      if (match && match[1].trim().length > 0) {
        return match[1].trim();
      }
    }
    return rawWardrobe ? rawWardrobe.trim().replace(/\.$/, '') : 'standard attire';
  }

  private getCleanCameraForOTS(
    camName: string,
    availableCameras: Array<{ name: string; type: string }>
  ): string {
    const lowerCam = camName.toLowerCase();
    const availableCameraNames = availableCameras.map(c => c.name);

    const findMatch = (candidates: string[]) => {
      for (const c of candidates) {
        const found = availableCameraNames.find(ac => ac.toLowerCase() === c.toLowerCase());
        if (found) return found;
      }
      return null;
    };

    // Case 1: Courtroom
    if (lowerCam.includes('lawyer_to_witness')) {
      const match = findMatch(['CAM_witness_cu', 'CAM_witness_single', 'CAM_witness_mcu']);
      if (match) return match;
    }
    if (lowerCam.includes('witness_to_lawyer')) {
      const match = findMatch(['CAM_lawyer_cu', 'CAM_lawyer_single', 'CAM_lawyer_mcu', 'CAM_prosecutor_standing_cu', 'CAM_prosecutor_standing_mcu']);
      if (match) return match;
    }

    // Case 2: Crowd / Protagonist
    if (lowerCam.includes('through_crowd')) {
      const match = findMatch(['CAM_cu_protagonist_clean', 'CAM_mcu_protagonist_clean', 'CAM_cu_protagonist', 'CAM_mcu_protagonist']);
      if (match) return match;
    }

    // Case 3: Standard actor letters (a, b, c, d)
    let subjectLetter = '';
    const overMatch = camName.match(/CAM_ots_([a-z])_over_([a-z])/i);
    if (overMatch) {
      subjectLetter = overMatch[1].toLowerCase();
    } else {
      const toMatch = camName.match(/CAM_ots_([a-z])_to_([a-z])/i);
      if (toMatch) {
        subjectLetter = toMatch[2].toLowerCase();
      }
    }

    if (subjectLetter) {
      const candidates = [
        `CAM_mcu_${subjectLetter}_clean`,
        `CAM_cu_${subjectLetter}_clean`,
        `CAM_mcu_${subjectLetter}`,
        `CAM_cu_${subjectLetter}`,
        `CAM_mcu_${subjectLetter}_dirty`,
        `CAM_cu_${subjectLetter}_dirty`,
      ];
      const match = findMatch(candidates);
      if (match) return match;

      // Fallback 3a: Search template cameras for MCU/CU matching the subject letter
      const matchingTypeAndSubject = availableCameras.find(c =>
        (c.type === 'MCU' || c.type === 'CU') &&
        !c.name.toLowerCase().includes('ots') &&
        c.name.toLowerCase().includes(`_${subjectLetter}`)
      );
      if (matchingTypeAndSubject) return matchingTypeAndSubject.name;
    }

    // Fallback 3b: Find any non-OTS MCU/CU camera
    const anyMcuCu = availableCameras.find(c =>
      (c.type === 'MCU' || c.type === 'CU') &&
      !c.name.toLowerCase().includes('ots')
    );
    if (anyMcuCu) return anyMcuCu.name;

    return camName;
  }
}
