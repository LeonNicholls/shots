/**
 * edl-builder.ts — Constructs an EditDecisionList from a DirectorSequence
 * and an optional set of RenderManifests.
 *
 * The EDL captures source/record timing, transitions, and audio track
 * assignments so downstream tools can:
 * 1. Build an FFmpeg concat with handles and crossfades (programmatic assembly).
 * 2. Export to OTIO JSON for handoff to DaVinci Resolve / Premiere.
 */

import type { DirectorSequence, DirectorShot } from '../schemas/director-sequence';
import type { RenderManifest, RenderManifestShot } from '../schemas/render-manifest';
import type { EditDecision, EditDecisionList, EDLAudioTrack } from '../schemas/edl-schema';
import type { SoundManifest } from './timeline-audio-mixer';

export interface EdlSoundContext {
  soundManifest?: SoundManifest | null;
  shotAudioMeta?: Record<
    string,
    {
      foleyAudioPaths?: Array<{
        path: string;
        offsetSec?: number;
        volume?: number;
      }>;
    }
  >;
}

// ---------------------------------------------------------------------------
// Public API
// ---------------------------------------------------------------------------

/**
 * Build an EDL from a director sequence and optional render manifests.
 * Walks scenes/shots in order, computing cumulative timeline positions.
 */
export function buildEDL(
  sequence: DirectorSequence,
  manifests?: RenderManifest[],
  soundContext?: EdlSoundContext,
): EditDecisionList {
  // Index manifest shots by shot_id for O(1) lookup
  const manifestIndex = new Map<string, RenderManifestShot>();
  if (manifests) {
    for (const manifest of manifests) {
      for (const shot of manifest.shots) {
        manifestIndex.set(shot.shot_id, shot);
      }
    }
  }

  const decisions: EditDecision[] = [];
  let timelineCursor = 0;

  for (const scene of sequence.scenes) {
    for (const shot of scene.shots) {
      const manifestShot = manifestIndex.get(shot.shot_id);
      const duration = shot.target_duration_seconds;
      const handlePre = shot.handle_pre_seconds ?? 0;
      const handlePost = shot.handle_post_seconds ?? 0;

      // Source timing: handles extend the source range beyond the cut point
      const sourceIn = handlePre;
      const sourceOut = handlePre + duration;
      const mediaDuration = duration + handlePre + handlePost;

      // Record timing: position on the master timeline
      const recordIn = timelineCursor;
      const recordOut = timelineCursor + duration;

      // Map transition_out to EDL transition enum
      const transitionOut = mapTransition(shot.transition_out);

      // Build audio tracks from manifest paths and optional sound context
      const audioTracks = buildAudioTracks(shot, manifestShot, scene.scene_id, soundContext);

      decisions.push({
        shot_id: shot.shot_id,
        scene_id: scene.scene_id,
        source_path: manifestShot?.assembled_path ?? manifestShot?.video_path ?? undefined,
        source_in_s: sourceIn,
        source_out_s: sourceOut,
        record_in_s: recordIn,
        record_out_s: recordOut,
        media_duration_s: mediaDuration,
        transition_in: 'cut',
        transition_out: transitionOut,
        transition_duration_s: 0,
        audio_tracks: audioTracks,
        cutaways: [],
      });

      timelineCursor = recordOut;
    }
  }

  return {
    movie_id: sequence.movie_id,
    created_at: new Date().toISOString(),
    frame_rate: 24,
    decisions,
    total_duration_s: timelineCursor,
  };
}

// ---------------------------------------------------------------------------
// OTIO & FCPXML Export
// ---------------------------------------------------------------------------

/**
 * Exports an EDL as an OpenTimelineIO (OTIO) compatible JSON string.
 * Produces a multi-track OTIO structure with video (V1 + optional V2 cutaways)
 * and discrete audio stem tracks.
 */
export function exportOTIO(edl: EditDecisionList): string {
  const fps = edl.frame_rate || 24;

  const videoClips = edl.decisions.map((d) => ({
    OTIO_SCHEMA: 'Clip.2',
    name: d.shot_id,
    source_range: {
      OTIO_SCHEMA: 'TimeRange.1',
      start_time: {
        OTIO_SCHEMA: 'RationalTime.1',
        value: Math.round(d.source_in_s * fps),
        rate: fps,
      },
      duration: {
        OTIO_SCHEMA: 'RationalTime.1',
        value: Math.round((d.source_out_s - d.source_in_s) * fps),
        rate: fps,
      },
    },
    media_reference: d.source_path
      ? {
          OTIO_SCHEMA: 'ExternalReference.1',
          target_url: d.source_path,
          available_range: {
            OTIO_SCHEMA: 'TimeRange.1',
            start_time: {
              OTIO_SCHEMA: 'RationalTime.1',
              value: 0,
              rate: fps,
            },
            duration: {
              OTIO_SCHEMA: 'RationalTime.1',
              value: Math.round((d.media_duration_s ?? (d.source_out_s - d.source_in_s)) * fps),
              rate: fps,
            },
          },
        }
      : { OTIO_SCHEMA: 'MissingReference.1' },
    metadata: {
      scene_id: d.scene_id,
      transition_in: d.transition_in,
      transition_out: d.transition_out,
    },
  }));

  // Build Track V2 (Cutaways) with alternating Gap.1 and Clip.2 items if any cutaways exist
  const hasCutaways = edl.decisions.some((d) => (d.cutaways?.length ?? 0) > 0);
  const v2Children: any[] = [];
  if (hasCutaways) {
    const allCutaways = edl.decisions
      .flatMap((d) => d.cutaways ?? [])
      .sort((a, b) => a.record_in_s - b.record_in_s);

    let cursorFrames = 0;
    for (const cw of allCutaways) {
      const cwStartFrames = Math.round(cw.record_in_s * fps);
      const cwDurFrames = Math.round((cw.source_out_s - cw.source_in_s) * fps);
      const cwSrcInFrames = Math.round(cw.source_in_s * fps);

      if (cwStartFrames > cursorFrames) {
        v2Children.push({
          OTIO_SCHEMA: 'Gap.1',
          name: 'v2_gap',
          source_range: {
            OTIO_SCHEMA: 'TimeRange.1',
            start_time: { OTIO_SCHEMA: 'RationalTime.1', value: 0, rate: fps },
            duration: { OTIO_SCHEMA: 'RationalTime.1', value: cwStartFrames - cursorFrames, rate: fps },
          },
        });
      }

      v2Children.push({
        OTIO_SCHEMA: 'Clip.2',
        name: cw.shot_id,
        source_range: {
          OTIO_SCHEMA: 'TimeRange.1',
          start_time: {
            OTIO_SCHEMA: 'RationalTime.1',
            value: cwSrcInFrames,
            rate: fps,
          },
          duration: {
            OTIO_SCHEMA: 'RationalTime.1',
            value: cwDurFrames,
            rate: fps,
          },
        },
        media_reference: cw.source_path
          ? {
              OTIO_SCHEMA: 'ExternalReference.1',
              target_url: cw.source_path,
              available_range: {
                OTIO_SCHEMA: 'TimeRange.1',
                start_time: { OTIO_SCHEMA: 'RationalTime.1', value: 0, rate: fps },
                duration: {
                  OTIO_SCHEMA: 'RationalTime.1',
                  value: Math.round((cw.media_duration_s ?? (cw.source_out_s - cw.source_in_s)) * fps),
                  rate: fps,
                },
              },
            }
          : { OTIO_SCHEMA: 'MissingReference.1' },
        metadata: {
          scene_id: cw.scene_id,
          kind: cw.kind,
          placement: cw.placement,
        },
      });

      cursorFrames = cwStartFrames + cwDurFrames;
    }

    const totalFrames = Math.round(edl.total_duration_s * fps);
    if (totalFrames > cursorFrames) {
      v2Children.push({
        OTIO_SCHEMA: 'Gap.1',
        name: 'v2_tail_gap',
        source_range: {
          OTIO_SCHEMA: 'TimeRange.1',
          start_time: { OTIO_SCHEMA: 'RationalTime.1', value: 0, rate: fps },
          duration: { OTIO_SCHEMA: 'RationalTime.1', value: totalFrames - cursorFrames, rate: fps },
        },
      });
    }
  }

  // Build stem audio tracks (Dialogue A1, Ambient A2, Foley A3, Music A4)
  const buildAudioTrackClips = (trackType: 'dialogue' | 'ambient' | 'foley' | 'music') => {
    return edl.decisions.map((d) => {
      const match = d.audio_tracks.find((at) => at.type === trackType);
      const durSec = d.record_out_s - d.record_in_s;
      const durFrames = Math.round(durSec * fps);
      const startOffsetSec = match?.offset_s || 0;

      return {
        OTIO_SCHEMA: 'Clip.2',
        name: match ? `${d.shot_id}_${trackType}` : `${d.shot_id}_gap`,
        source_range: {
          OTIO_SCHEMA: 'TimeRange.1',
          start_time: {
            OTIO_SCHEMA: 'RationalTime.1',
            value: Math.round(startOffsetSec * fps),
            rate: fps,
          },
          duration: {
            OTIO_SCHEMA: 'RationalTime.1',
            value: durFrames,
            rate: fps,
          },
        },
        media_reference: match?.path
          ? {
              OTIO_SCHEMA: 'ExternalReference.1',
              target_url: match.path,
            }
          : { OTIO_SCHEMA: 'MissingReference.1' },
      };
    });
  };

  const timeline = {
    OTIO_SCHEMA: 'Timeline.1',
    name: edl.movie_id,
    global_start_time: {
      OTIO_SCHEMA: 'RationalTime.1',
      value: 0,
      rate: fps,
    },
    tracks: {
      OTIO_SCHEMA: 'Stack.1',
      children: [
        {
          OTIO_SCHEMA: 'Track.1',
          name: 'V1',
          kind: 'Video',
          children: videoClips,
        },
        ...(hasCutaways
          ? [
              {
                OTIO_SCHEMA: 'Track.1',
                name: 'V2 (Cutaways)',
                kind: 'Video',
                children: v2Children,
              },
            ]
          : []),
        {
          OTIO_SCHEMA: 'Track.1',
          name: 'A1 (Dialogue)',
          kind: 'Audio',
          children: buildAudioTrackClips('dialogue'),
        },
        {
          OTIO_SCHEMA: 'Track.1',
          name: 'A2 (Room Tone)',
          kind: 'Audio',
          children: buildAudioTrackClips('ambient'),
        },
        {
          OTIO_SCHEMA: 'Track.1',
          name: 'A3 (Foley)',
          kind: 'Audio',
          children: buildAudioTrackClips('foley'),
        },
        {
          OTIO_SCHEMA: 'Track.1',
          name: 'A4 (Score)',
          kind: 'Audio',
          children: buildAudioTrackClips('music'),
        },
      ],
    },
  };

  return JSON.stringify(timeline, null, 2);
}

/**
 * Exports an EDL as a Final Cut Pro XML (FCPXML v1.10) document for DaVinci Resolve and Final Cut Pro.
 * Places primary spine clips on V1/A1 (<spine>) and B-roll inserts/reactions on Track V2 (lane="1").
 */
export function exportFCPXML(edl: EditDecisionList): string {
  const fps = edl.frame_rate || 24;
  const frameDuration = `100/${Math.round(fps * 100)}s`;
  const totalFrames = Math.round(edl.total_duration_s * fps);
  const totalDurationStr = `${totalFrames}/${fps}s`;

  // Collect unique media assets
  const assetMap = new Map<string, { id: string; name: string; src: string; hasVideo: boolean; hasAudio: boolean }>();
  let assetCounter = 2; // r1 is format

  for (const d of edl.decisions) {
    if (d.source_path && !assetMap.has(d.source_path)) {
      const isAudioOnly = d.source_path.endsWith('.mp3') || d.source_path.endsWith('.wav') || d.source_path.endsWith('.aac');
      assetMap.set(d.source_path, {
        id: `r${assetCounter++}`,
        name: d.shot_id,
        src: d.source_path.startsWith('file://') ? d.source_path : `file://${d.source_path}`,
        hasVideo: !isAudioOnly,
        hasAudio: true,
      });
    }
    for (const cw of d.cutaways ?? []) {
      if (cw.source_path && !assetMap.has(cw.source_path)) {
        assetMap.set(cw.source_path, {
          id: `r${assetCounter++}`,
          name: cw.shot_id,
          src: cw.source_path.startsWith('file://') ? cw.source_path : `file://${cw.source_path}`,
          hasVideo: true,
          hasAudio: false,
        });
      }
    }
    for (const at of d.audio_tracks) {
      if (at.path && !assetMap.has(at.path)) {
        assetMap.set(at.path, {
          id: `r${assetCounter++}`,
          name: `${d.shot_id}_${at.type}`,
          src: at.path.startsWith('file://') ? at.path : `file://${at.path}`,
          hasVideo: false,
          hasAudio: true,
        });
      }
    }
  }

  const resourceXml = Array.from(assetMap.values()).map((a) => {
    return `        <asset id="${a.id}" name="${escapeXml(a.name)}" src="${escapeXml(a.src)}" start="0s" hasVideo="${a.hasVideo ? '1' : '0'}" hasAudio="${a.hasAudio ? '1' : '0'}"/>`;
  }).join('\n');

  const spineClips = edl.decisions.map((d) => {
    const durFrames = Math.round((d.record_out_s - d.record_in_s) * fps);
    const startOffsetFrames = Math.round(d.record_in_s * fps);
    const srcInFrames = Math.round(d.source_in_s * fps);
    const asset = d.source_path ? assetMap.get(d.source_path) : undefined;

    // Connected Track V2 cutaways (lane="1" above the V1 spine clip)
    const v2Children = (d.cutaways ?? []).map((cw) => {
      const cwAsset = cw.source_path ? assetMap.get(cw.source_path) : undefined;
      const cwDurFrames = Math.round((cw.source_out_s - cw.source_in_s) * fps);
      const cwOffsetFrames = srcInFrames + Math.round(cw.offset_s * fps);
      const cwSrcInFrames = Math.round(cw.source_in_s * fps);
      if (cwAsset) {
        return `                <clip name="${escapeXml(cw.shot_id)}" lane="1" offset="${cwOffsetFrames}/${fps}s" duration="${cwDurFrames}/${fps}s" start="${cwSrcInFrames}/${fps}s">
                    <video ref="${cwAsset.id}" offset="${cwSrcInFrames}/${fps}s" duration="${cwDurFrames}/${fps}s"/>
                </clip>`;
      }
      return '';
    }).filter(Boolean).join('\n');

    const audioChildren = d.audio_tracks.filter((at) => at.path && assetMap.has(at.path)).map((at) => {
      const aAsset = assetMap.get(at.path!)!;
      const aOffsetFrames = Math.round((at.offset_s || 0) * fps);
      const audioLane = at.type === 'dialogue' ? '-1' : at.type === 'ambient' ? '-2' : '-3';
      return `                <audio ref="${aAsset.id}" lane="${audioLane}" offset="${aOffsetFrames}/${fps}s" duration="${durFrames}/${fps}s" role="${at.type}"/>`;
    }).join('\n');

    const nestedLines = [v2Children, audioChildren].filter(Boolean).join('\n');

    if (asset) {
      return `            <clip name="${escapeXml(d.shot_id)}" offset="${startOffsetFrames}/${fps}s" duration="${durFrames}/${fps}s" start="${srcInFrames}/${fps}s">
                <video ref="${asset.id}" offset="${srcInFrames}/${fps}s" duration="${durFrames}/${fps}s"/>
${nestedLines ? nestedLines + '\n' : ''}            </clip>`;
    } else {
      return `            <gap name="${escapeXml(d.shot_id)}" offset="${startOffsetFrames}/${fps}s" duration="${durFrames}/${fps}s">
${nestedLines ? nestedLines + '\n' : ''}            </gap>`;
    }
  }).join('\n');

  return `<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE fcpxml>
<fcpxml version="1.10">
    <resources>
        <format id="r1" name="FFVideoFormat1080p24" frameDuration="${frameDuration}" width="1920" height="1080"/>
${resourceXml}
    </resources>
    <library>
        <event name="Movie Export">
            <project name="${escapeXml(edl.movie_id)}">
                <sequence format="r1" duration="${totalDurationStr}" tcStart="0s" tcFormat="NDF">
                    <spine>
${spineClips}
                    </spine>
                </sequence>
            </project>
        </event>
    </library>
</fcpxml>
`;
}

function escapeXml(unsafe: string): string {
  return unsafe.replace(/[<>&'"]/g, (c) => {
    switch (c) {
      case '<': return '&lt;';
      case '>': return '&gt;';
      case '&': return '&amp;';
      case '\'': return '&apos;';
      case '"': return '&quot;';
      default: return c;
    }
  });
}

// ---------------------------------------------------------------------------
// Internal helpers
// ---------------------------------------------------------------------------

function mapTransition(
  transitionOut: string | undefined,
): 'cut' | 'dissolve' | 'fade_to_black' | 'fade_to_white' {
  if (!transitionOut) return 'cut';
  const lower = transitionOut.toLowerCase();
  if (lower === 'dissolve' || lower.includes('dissolve')) return 'dissolve';
  if (lower === 'fade' || lower.includes('fade_to_black') || lower === 'fade_to_black') return 'fade_to_black';
  if (lower.includes('fade_to_white')) return 'fade_to_white';
  return 'cut';
}

function buildAudioTracks(
  shot: DirectorShot,
  manifestShot?: RenderManifestShot,
  sceneId?: string,
  soundContext?: EdlSoundContext,
): EDLAudioTrack[] {
  const tracks: EDLAudioTrack[] = [];
  const sceneSound = sceneId ? soundContext?.soundManifest?.scenes?.[sceneId] : undefined;
  const foleyMeta = soundContext?.shotAudioMeta?.[shot.shot_id]?.foleyAudioPaths;

  if (manifestShot?.voice_audio_path) {
    tracks.push({
      type: 'dialogue',
      path: manifestShot.voice_audio_path,
      volume: 1.5,
      offset_s: shot.audio?.dialogue_timing?.start_offset_s ?? shot.handle_pre_seconds ?? 0,
    });
  }

  if (manifestShot?.ambient_audio_path) {
    tracks.push({
      type: 'ambient',
      path: manifestShot.ambient_audio_path,
      volume: 0.20,
      offset_s: 0,
    });
  } else if (sceneSound?.room_tone_path) {
    tracks.push({
      type: 'ambient',
      path: sceneSound.room_tone_path,
      volume: 0.15,
      offset_s: 0,
    });
  }

  // Foley and sound effects from audio_meta.json or shot audio metadata
  if (foleyMeta && foleyMeta.length > 0) {
    for (const cue of foleyMeta) {
      tracks.push({
        type: 'foley',
        path: cue.path,
        volume: cue.volume ?? 0.6,
        offset_s: cue.offsetSec ?? 0,
      });
    }
  } else if (shot.audio?.foley_cues) {
    for (const cue of shot.audio.foley_cues) {
      tracks.push({
        type: 'foley',
        path: undefined,
        volume: cue.volume ?? 1.0,
        offset_s: cue.offset_s ?? 0,
      });
    }
  }

  // Score cue from sound manifest or audio metadata
  if (sceneSound?.score_path) {
    tracks.push({
      type: 'music',
      path: sceneSound.score_path,
      volume: 0.30,
      offset_s: 0,
    });
  } else if (shot.audio?.score_cue) {
    tracks.push({
      type: 'music',
      path: undefined,
      volume: 0.40,
      offset_s: 0,
    });
  }

  return tracks;
}

