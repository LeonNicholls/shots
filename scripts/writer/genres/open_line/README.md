The **the phone-call thriller** ("The Open Line") — it's the strongest showcase because it pushes the format to its AI-friendliest extreme: *one* face to keep consistent, *one* set, and the antagonist exists purely as voice — which also forces the most useful schema extension (a `voice_only` cast member and axis anchoring against a prop/zone instead of a second character).Both files are above — **"The Open Line"** genre spec plus a full example script, *The Same Storm*, following your one-room mystery structure beat for beat (disarm → anomaly → false calm/"one small thing" → checkmate, with the Fair Play insert landing in Part 2).

A few design decisions worth flagging:

**The three schema extensions** (documented in a `schema_extensions` block in the JSON so the pipeline can validate them):
1. `presence: voice_only` on `@THE_CALLER` — voice, engine, and voice_profile but no `dna`, no wardrobe, no gait, and he can never be assigned to a zone in a blocking directive.
2. `audio_bed` with `claimed:` and `actual:` layers — this is the genre's whole trick formalized: the delta between the two layers *is* the physical evidence, the way your declared `$PROPS` were. It also gives the sound-design stage of the pipeline a machine-readable instruction.
3. Axis anchoring against a prop or zone (`axis: DANA<->$SPEAKER`) — the speakerphone becomes the eyeline stand-in for the unseen party, which keeps your a_side/reverse coverage logic intact even with one character.

**Why the clue works for this pipeline specifically:** the solving evidence — thunder arriving on both channels with zero delay — is inherently *visualizable as an insert* (the dual-waveform laptop), satisfying your ECU-per-part rule without asking the video model to render anything hard. The twin-spike waveform is trivially generatable, and the emotional checkmate is carried by Dana's mask-crack (`goes completely still`) plus the caller's voice-only break — no on-screen multi-character performance anywhere in the script.

**Generation load:** one face, one set, three zones, five props, four beats of Z-axis movement. This is probably the lightest possible stress test of the full pipeline that still delivers a real twist.

