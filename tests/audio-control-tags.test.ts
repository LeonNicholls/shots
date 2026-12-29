import { describe, expect, it } from 'vitest';
import {
  describeAudioControlsForVideoPrompt,
  formatGeminiSpeechTurn,
  formatHiggsTaggedText,
  loadAudioControlTagCatalog,
  stripAudioControlTags,
} from '../src/utils/audio-control-tags';
import { DirectorDialogueSchema } from '../src/schemas/director-sequence';
import { DialogueSchema } from '../src/schemas/movie-document';

describe('audio-control-tags shared catalog and schemas', () => {
  it('loads the canonical Higgs v3 tag catalog with expected counts', () => {
    const catalog = loadAudioControlTagCatalog();
    expect(Object.keys(catalog.emotions)).toHaveLength(21);
    expect(Object.keys(catalog.styles)).toHaveLength(3);
    expect(Object.keys(catalog.prosody)).toHaveLength(10);
    expect(Object.keys(catalog.sfx)).toHaveLength(9);
    expect(catalog.emotions.sadness.strong_drift_risk).toBe(true);
    expect(catalog.emotions.amusement.strong_drift_risk).toBe(false);
  });

  it('formats inline tags with no trailing space, strong-emotion shift, and paired SFX cues', () => {
    const strong = formatHiggsTaggedText('This is over right now.', {
      emotion: 'sad',
      style: 'whisper',
    });
    expect(strong).toBe('<|style:whispering|>This <|emotion:sadness|>is over right now.');

    const mildWithSfx = formatHiggsTaggedText('That was actually funny.', {
      emotion: 'amused',
      sfx: [{ type: 'laugh', position: 'start' }],
      prosody: ['beat', 'slow'],
    });
    expect(mildWithSfx).toBe(
      '<|sfx:laughter|>Haha <|prosody:pause|> <|prosody:speed_slow|><|emotion:amusement|>That was actually funny.',
    );
  });

  it('strips inline tags cleanly for video prompt dialogue quotes', () => {
    const raw = '<|style:whispering|>Keep <|emotion:anger|>your voice down. <|sfx:sigh|>Ahh';
    expect(stripAudioControlTags(raw)).toBe('Keep your voice down. Ahh');
  });

  it('renders structured controls into natural-language video prompt direction', () => {
    const desc = describeAudioControlsForVideoPrompt({
      style: 'whispering',
      emotion: 'fear',
      prosody: ['speed_fast'],
      sfx: [{ type: 'sigh' }],
    });
    expect(desc).toContain('whispered softly');
    expect(desc).toContain('fear');
    expect(desc).toContain('brisk');
    expect(desc).toContain('sigh');
  });

  it('parses DirectorDialogueSchema and DialogueSchema both with and without optional controls', () => {
    const minimalDir = DirectorDialogueSchema.parse({
      speaker_id: 'CLAIRE_EATON',
      text: 'Your tea is getting cold.',
    });
    expect(minimalDir.tagged_text).toBeUndefined();
    expect(minimalDir.audio_controls).toBeUndefined();

    const richDir = DirectorDialogueSchema.parse({
      speaker_id: 'CLAIRE_EATON',
      text: 'Your tea is getting cold.',
      emotion: 'amusement',
      tagged_text: '<|emotion:amusement|>Your tea is getting cold.',
      audio_controls: {
        emotion: 'amusement',
        prosody: ['expressive_low'],
      },
    });
    expect(richDir.tagged_text).toContain('<|emotion:amusement|>');
    expect(richDir.audio_controls?.emotion).toBe('amusement');

    const richMovie = DialogueSchema.parse({
      speaker_id: 'HASSAN_CALLAHAN',
      text: 'Sheet stays open.',
      emotion: 'determination',
      audio_controls: {
        emotion: 'determination',
        prosody: ['pitch_low'],
      },
    });
    expect(richMovie.audio_controls?.prosody).toEqual(['pitch_low']);
  });

  it('maps catalog entries to Gemini TTS style strings and angle-bracket inline tags', () => {
    const catalog = loadAudioControlTagCatalog();
    for (const [k, spec] of Object.entries(catalog.emotions)) {
      expect(spec.gemini_style, `emotion ${k}`).toBeTruthy();
    }
    for (const [k, spec] of Object.entries(catalog.styles)) {
      expect(spec.gemini_style, `style ${k}`).toBeTruthy();
    }
    for (const [k, spec] of Object.entries(catalog.prosody)) {
      if (spec.is_pause) {
        expect(spec.gemini_tag, `pause prosody ${k}`).toMatch(/^<[^>]+>$/);
      } else if (k === 'pitch_low' || k === 'pitch_high' || k === 'speed_slow' || k === 'speed_fast') {
        expect(spec.gemini_style, `omitted prosody ${k}`).toBe('');
      } else {
        expect(spec.gemini_style, `prosody ${k}`).toBeTruthy();
      }
    }
    expect(catalog.sfx.burping.gemini_tag).toBeNull();
    expect(catalog.sfx.humming.gemini_tag).toBeNull();

    const shortTurn = formatGeminiSpeechTurn('<|style:whispering|>Wait here. This is over.', {
      style: 'whisper',
      emotion: 'sad',
      prosody: ['pause', 'slow'],
      sfx: [
        { type: 'laugh', position: 'start' },
        { type: 'humming', position: 'end' },
      ],
    });
    expect(shortTurn.text).toBe('<laugh> Wait here. This is over.');
    expect(shortTurn.text).not.toContain('<|');
    expect(shortTurn.text).not.toContain('Haha');
    expect(shortTurn.style).toBe('whispering, subdued, sad');

    const longTurn = formatGeminiSpeechTurn('Wait right here by the desk. This whole hearing is over.', {
      prosody: ['pitch_low', 'speed_slow', 'expressive_low', 'pause'],
    });
    expect(longTurn.text).toBe('Wait right here by the desk. <short pause> This whole hearing is over.');
    expect(longTurn.style).toBe('understated, restrained');

    const longPauseShortTurn = formatGeminiSpeechTurn('Sheet stays open. Wait.', {
      prosody: ['pitch_low', 'long_pause'],
    });
    expect(longPauseShortTurn.text).toBe('Sheet stays open. <long pause> Wait.');
    expect(longPauseShortTurn.style).toBe('');
  });
});
