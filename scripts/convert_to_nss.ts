import fs from 'node:fs/promises';
import path from 'node:path';

// Standard mapping of keywords to set_ids
const SET_MAPPINGS: Record<string, string> = {
  hospital: 'hospital_patient_room',
  convenience: 'convenience_store',
  mart: 'convenience_store',
  store: 'convenience_store',
  warehouse: 'warehouse',
  courtroom: 'courtroom',
  court: 'courtroom',
  cell: 'prison_cell',
  prison: 'prison_cell',
  porch: 'front_porch',
  subway: 'subway_car',
  bar: 'tavern',
  tavern: 'tavern',
  kitchen: 'kitchen',
  theater: 'movie_theater',
  ballroom: 'ballroom',
};

const ZONES_MAPPING: Record<string, string[]> = {
  hospital_patient_room: ['patient_in_bed_zone', 'visitor_chair_zone', 'bedside_zone', 'doorway_zone'],
  convenience_store: ['counter', 'coffee_station', 'door'],
  courtroom: ['judge_bench_zone', 'witness_stand_zone', 'defense_table_zone', 'prosecution_table_zone'],
};

async function main() {
  const fountainPath = process.argv[2];
  const metadataPath = process.argv[3];
  const outputPath = process.argv[4];

  if (!fountainPath) {
    console.log('Usage: npx tsx scripts/convert_to_nss.ts <input.fountain> [metadata.json] [output.nss.md]');
    process.exit(1);
  }

  const resolvedMetadataPath = metadataPath || fountainPath.replace(/\.fountain$/, '_metadata.json');
  const resolvedOutputPath = outputPath || fountainPath.replace(/\.fountain$/, '.nss.md');

  try {
    const fountainContent = await fs.readFile(fountainPath, 'utf-8');
    let metadata: any = { characters: [], locations: [], props: [] };

    try {
      const metaContent = await fs.readFile(resolvedMetadataPath, 'utf-8');
      metadata = JSON.parse(metaContent);
    } catch (e) {
      console.log(`⚠️ Metadata file not found or invalid: ${resolvedMetadataPath}. Will auto-generate stubs.`);
    }

    const lines = fountainContent.split(/\r?\n/);
    const titlePage: Record<string, string> = {};
    const bodyLines: string[] = [];

    // Parse Title Page
    let inTitlePage = true;
    for (const line of lines) {
      const trimmed = line.trim();
      if (inTitlePage) {
        const m = line.match(/^([A-Za-z][A-Za-z ]*):\s*(.*)$/);
        if (m) {
          titlePage[m[1].trim()] = m[2].trim();
        } else if (trimmed === '') {
          inTitlePage = false;
        } else if (trimmed.startsWith('INT.') || trimmed.startsWith('EXT.') || trimmed.startsWith('EST.')) {
          inTitlePage = false;
          bodyLines.push(line);
        } else {
          inTitlePage = false;
          bodyLines.push(line);
        }
      } else {
        bodyLines.push(line);
      }
    }

    const title = titlePage['Title'] || 'Untitled Movie';
    const author = titlePage['Author'] || 'Writer';
    const draftDate = titlePage['Draft date'] || new Date().toISOString().split('T')[0];

    const charactersFound = new Set<string>();
    const locationsFound = new Set<string>();

    for (let i = 0; i < bodyLines.length; i++) {
      const line = bodyLines[i].trim();
      if (!line) continue;

      if (/^(INT\.|EXT\.|EST\.|INT\.\/EXT\.|I\/E\.)/i.test(line)) {
        locationsFound.add(line.toUpperCase());
        continue;
      }

      const isCue = /^[A-Z][A-Z0-9_]*(\s*\(.*\))?$/.test(line) && 
                    !line.startsWith('@') && !line.startsWith('$') && !line.startsWith('#') &&
                    (i === 0 || bodyLines[i - 1].trim() === '');
      if (isCue) {
        const charName = line.replace(/\s*\(.*\)/, '').trim();
        if (charName.length > 1) {
          charactersFound.add(charName);
        }
      }
    }

    const castDeclarations: string[] = [];
    const metaCharsMap = new Map<string, any>();
    if (metadata.characters) {
      for (const char of metadata.characters) {
        metaCharsMap.set(char.id.toUpperCase(), char);
      }
    }

    const allChars = new Set([...charactersFound, ...metaCharsMap.keys()]);
    for (const charName of allChars) {
      const meta = metaCharsMap.get(charName) || {};
      const dna = meta.dna_prompt || `A physical description of @${charName} goes here.`;
      const voice = meta.voice_ref_wav || `voices/${charName}.wav`;
      const sex = meta.sex;
      const age = meta.age || '30s';

      castDeclarations.push(`@${charName}`);
      castDeclarations.push(`  dna: ${dna}`);
      if (sex) {
        castDeclarations.push(`  sex: ${sex}`);
      }
      castDeclarations.push(`  age: ${age}`);
      castDeclarations.push(`  voice: ${voice}`);
      castDeclarations.push('');
    }

    const propDeclarations: string[] = [];
    if (metadata.props) {
      for (const prop of metadata.props) {
        propDeclarations.push(`$${prop.id.toUpperCase()}: ${prop.prompt}`);
      }
    }

    const setDeclarations: string[] = [];
    const metaLocsMap = new Map<string, any>();
    if (metadata.locations) {
      for (const loc of metadata.locations) {
        metaLocsMap.set(loc.id.toUpperCase(), loc);
      }
    }

    const setRefNames = new Map<string, string>();

    for (const rawHeading of locationsFound) {
      const slugParts = rawHeading.split('-');
      const slugBase = slugParts[0].replace(/^(INT\.|EXT\.|EST\.|INT\.\/EXT\.|I\/E\.)/i, '').trim();
      const setRefName = slugBase.replace(/[^A-Z0-9_]/gi, '_').toUpperCase();

      setRefNames.set(rawHeading, setRefName);

      let guessedSetId = 'convenience_store';
      const headingLower = rawHeading.toLowerCase();
      for (const [kw, sid] of Object.entries(SET_MAPPINGS)) {
        if (headingLower.includes(kw)) {
          guessedSetId = sid;
          break;
        }
      }

      let normalizedSlug = rawHeading;
      if (!rawHeading.includes(' - ')) {
        normalizedSlug = `${rawHeading} - DAY`;
      }

      const meta = metaLocsMap.get(setRefName) || metaLocsMap.get(rawHeading) || {};
      const desc = meta.location_prompt || `Interior description of ${rawHeading}.`;
      const zones = ZONES_MAPPING[guessedSetId] || ['center_zone', 'doorway_zone'];

      setDeclarations.push(`#${setRefName}`);
      setDeclarations.push(`  slug: ${normalizedSlug}`);
      setDeclarations.push(`  set_id: ${guessedSetId}`);
      setDeclarations.push(`  desc: ${desc}`);
      setDeclarations.push(`  zones: ${zones.map(z => `{${z}}`).join(', ')}`);
      setDeclarations.push('');
    }

    let output = '';
    output += `Title: ${title}\n`;
    output += `Author: ${author}\n`;
    output += `Draft date: ${draftDate}\n`;
    output += `Format: Screenplay v0.1\n`;
    output += `Global Style: Cinematic\n\n`;

    output += `/*== CAST ==\n`;
    output += castDeclarations.join('\n');
    output += `== PROPS ==\n`;
    if (propDeclarations.length > 0) {
      output += propDeclarations.join('\n') + '\n';
    }
    output += `\n== SETS ==\n`;
    output += setDeclarations.join('\n');
    output += `==*/\n\n`;

    let currentSetRef: string | null = null;
    let beatCounter = 1;

    for (let i = 0; i < bodyLines.length; i++) {
      let line = bodyLines[i];
      const trimmed = line.trim();

      if (!trimmed) {
        output += '\n';
        continue;
      }

      if (/^(INT\.|EXT\.|EST\.|INT\.\/EXT\.|I\/E\.)/i.test(trimmed)) {
        const uppercaseHeading = trimmed.toUpperCase();
        const setRef = setRefNames.get(uppercaseHeading) || setRefNames.get(trimmed);
        if (setRef) {
          currentSetRef = setRef;
          output += `#${setRef}\n`;
        } else {
          output += `${trimmed}\n`;
        }
        continue;
      }

      const isCue = /^[A-Z][A-Z0-9_]*(\s*\(.*\))?$/.test(trimmed) && 
                    !trimmed.startsWith('@') && !trimmed.startsWith('$') && !trimmed.startsWith('#') &&
                    (i === 0 || bodyLines[i - 1].trim() === '');

      if (isCue) {
        output += `${trimmed}\n`;
        continue;
      }

      let processedLine = line;

      // Replace characters
      for (const charName of allChars) {
        const regex = new RegExp(`\\b${charName}\\b`, 'g');
        processedLine = processedLine.replace(regex, `@${charName}`);
      }

      // Replace props
      if (metadata.props) {
        for (const prop of metadata.props) {
          const regex = new RegExp(`\\b${prop.id}\\b`, 'gi');
          processedLine = processedLine.replace(regex, `$${prop.id.toUpperCase()}`);
        }
      }

      if (currentSetRef && (i === 0 || bodyLines[i - 1].trim() === '') && !processedLine.startsWith('>>') && !processedLine.startsWith('>')) {
        const mentionedActors = Array.from(allChars).filter(char => processedLine.includes(`@${char}`));
        let axisPart = '';
        if (mentionedActors.length >= 2) {
          axisPart = ` | axis: ${mentionedActors[0]}<->${mentionedActors[1]} | a_side: north`;
        }
        
        output += `>> beat_${beatCounter++}${axisPart}\n`;
      }

      output += `${processedLine}\n`;
    }

    await fs.writeFile(resolvedOutputPath, output, 'utf-8');
    console.log(`✅ Converted ${fountainPath} to ${resolvedOutputPath} successfully!`);
  } catch (err) {
    console.error('❌ Conversion failed:', err);
    process.exit(1);
  }
}

main();
