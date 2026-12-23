import fs from 'fs';
import path from 'path';
import { z } from 'zod';

export const TemplateSchema = z.object({
  archetype_id: z.string(),
  version: z.string(),
  description: z.string(),
  slots: z.object({
    actors: z.array(z.object({
      id: z.string(),
      default_position: z.string(),
      required: z.boolean(),
    })),
    hero_props: z.array(z.object({
      id: z.string(),
      surface: z.string().nullable(),
      required: z.boolean(),
      default_location: z.array(z.number()).optional(),
    })),
    fixed_props: z.array(z.any()),
  }),
  cameras: z.array(z.object({
    name: z.string(),
    type: z.string(),
    use_for: z.array(z.string()),
    hide: z.array(z.string()).optional(),
  })),
  blocking_pattern: z.object({
    pattern_id: z.string(),
    num_actors: z.number(),
    arrangement: z.string(),
    zone_requirements: z.array(z.object({
      slot_id: z.string(),
      posture: z.string(),
      zone_tags: z.array(z.string()),
      face_target: z.string(),
    })),
    hero_prop_surfaces: z.array(z.string()).optional(),
  }).optional(),
  posture_variants: z.record(z.record(z.object({
    asset_id: z.string(),
    object_name: z.string(),
    default_posture: z.string()
  }))).optional(),
  cinematography_guide: z.object({
    /** General cinematography rules specific to this standing set / archetype. */
    rules: z.array(z.string()),
    /** Maps role_hint values to preferred camera name prefixes. */
    role_camera_mapping: z.record(z.string()).optional(),
    /** Suggested shot sequence patterns for common dramatic beats. */
    shot_sequence_patterns: z.array(z.string()).optional(),
  }).optional(),
});

export type Template = z.infer<typeof TemplateSchema>;

export class TemplateCatalog {
  private templates: Map<string, Template> = new Map();

  constructor(private templatesDir: string) {}

  async load() {
    if (!fs.existsSync(this.templatesDir)) {
      return;
    }

    const dirs = fs.readdirSync(this.templatesDir);
    for (const dirName of dirs) {
      const templateJsonPath = path.join(this.templatesDir, dirName, 'template.json');
      if (fs.existsSync(templateJsonPath)) {
        try {
          const content = JSON.parse(fs.readFileSync(templateJsonPath, 'utf-8'));
          const template = TemplateSchema.parse(content);
          this.templates.set(template.archetype_id, template);
        } catch (err) {
          console.warn(`⚠️ Failed to load template from ${templateJsonPath}:`, err);
        }
      }
    }
  }

  getTemplate(id: string): Template | undefined {
    return this.templates.get(id);
  }

  getAllTemplates(): Template[] {
    return Array.from(this.templates.values());
  }

  getSummary(): string {
    return this.getAllTemplates()
      .map(t => {
        const cameras = t.cameras.map(c => `      - ${c.name} (${c.type}): ${c.use_for.join(', ')}`).join('\n');
        const actors = t.slots.actors.map(a => `      - ${a.id}`).join('\n');
        const props = t.slots.hero_props.map(p => `      - ${p.id}`).join('\n');
        const blocking = t.blocking_pattern
          ? `    Blocking: ${t.blocking_pattern.arrangement} (${t.blocking_pattern.num_actors} actors)`
          : '';
        let guide = '';
        if (t.cinematography_guide) {
          const g = t.cinematography_guide;
          const rules = g.rules.map((r, i) => `      ${i + 1}. ${r}`).join('\n');
          guide = `\n    Cinematography Guide:\n${rules}`;
          if (g.role_camera_mapping) {
            const mapping = Object.entries(g.role_camera_mapping)
              .map(([role, cams]) => `      - ${role}: ${cams}`)
              .join('\n');
            guide += `\n    Role-Camera Mapping:\n${mapping}`;
          }
          if (g.shot_sequence_patterns && g.shot_sequence_patterns.length > 0) {
            const patterns = g.shot_sequence_patterns.map(p => `      - ${p}`).join('\n');
            guide += `\n    Shot Sequence Patterns:\n${patterns}`;
          }
        }
        return `- ${t.archetype_id}: ${t.description}
    Actors:
${actors}
    Hero Props:
${props}
    Cameras:
${cameras}${blocking ? '\n' + blocking : ''}${guide}`;
      })
      .join('\n\n');
  }
}
