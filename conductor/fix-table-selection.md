# Update Table Asset Selection Logic

## Objective
Update the ContentParser to ensure the square_table asset is selected for table scenes with 1-4 characters, and dining_table is only used for 5+ characters.

## Key Files & Context
- src/pipeline/content-parser.ts: The system instructions provided to the LLM dictate asset selection. Currently, the instructions loosely recommend square_table for two-person scenes, but the worked example contradicts this by explicitly using dining_table for a two-person scene.

## Implementation Steps
1. **Update System Instruction for Table Scenes:**
   Modify the instruction in src/pipeline/content-parser.ts to explicitly instruct the LLM to use square_table for 1-4 characters and dining_table only for 5 or more characters.

2. **Update the Worked Example:**
   Modify the WORKED EXAMPLE (RESTAURANT) in src/pipeline/content-parser.ts to use square_table instead of dining_table to align with the new instructions.

## Verification & Testing
- Run npm test content-parser or the relevant integration test to ensure the prompt updates haven't broken the parser schema or behavior.
