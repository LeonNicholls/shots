"""story_extractor.py — Parses STORY_IDEAS.md into a structured test benchmark matrix.

Extracts story ideas across all 22 genres into a standardized JSON format:
[
  {
    "genre_id": "one_room_mystery",
    "idea_index": 1,
    "title": "The Watering Can",
    "prompt": "An executive claims he arrived at his lake house...",
    "category_tag": "Time-marking physics — the clue is a clock nobody set"
  },
  ...
]
"""

import os
import sys
import re
import json
from typing import List, Dict, Any, Optional


def extract_stories_from_markdown(markdown_text: str) -> List[Dict[str, Any]]:
    """Parses STORY_IDEAS.md text into a structured list of story idea dictionaries."""
    stories: List[Dict[str, Any]] = []
    lines = markdown_text.splitlines()

    current_genre: Optional[str] = None
    current_category = ""
    current_item: Optional[Dict[str, Any]] = None

    genre_header_re = re.compile(r"^##\s+.*?\(`([a-z0-9_]+)`\)")
    category_re = re.compile(r"^\*\*([^*]+)\*\*\s*$")
    item_re = re.compile(r"^(\d+)\.\s+\*\*([^*]+)\*\*\s*—\s*(.*)$")
    item_re_alt = re.compile(r"^(\d+)\.\s+\*\*([^*]+)\*\*\s*-\s*(.*)$")

    for line in lines:
        line_strip = line.strip()

        # 1. Check for genre header
        genre_match = genre_header_re.match(line_strip)
        if genre_match:
            if current_item:
                stories.append(current_item)
                current_item = None
            current_genre = genre_match.group(1)
            current_category = "General"
            continue

        if not current_genre:
            continue

        # 2. Check for sub-category header
        cat_match = category_re.match(line_strip)
        if cat_match and not line_strip.startswith("##"):
            tag_text = cat_match.group(1).strip()
            # Avoid matching bold labels that look like notes
            if len(tag_text) > 3 and not tag_text.lower().startswith("pipeline"):
                current_category = tag_text
                continue

        # 3. Check for numbered item
        item_match = item_re.match(line_strip) or item_re_alt.match(line_strip)
        if item_match:
            if current_item:
                stories.append(current_item)
                current_item = None

            index = int(item_match.group(1))
            title = item_match.group(2).strip()
            prompt_start = item_match.group(3).strip()

            current_item = {
                "genre_id": current_genre,
                "idea_index": index,
                "title": title,
                "prompt": prompt_start,
                "category_tag": current_category,
            }
            continue

        # 4. Continuation line for current item
        if current_item and line_strip:
            if line_strip.startswith("##") or line_strip.startswith("Pipeline notes"):
                stories.append(current_item)
                current_item = None
            elif not line_strip.startswith("```") and not line_strip.startswith("---"):
                current_item["prompt"] += " " + line_strip

    if current_item:
        stories.append(current_item)

    return stories


def extract_and_save_fixtures(
    ideas_file_path: Optional[str] = None,
    output_json_path: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Reads STORY_IDEAS.md and writes fixtures/story_matrix.json."""
    base_dir = os.path.dirname(os.path.abspath(__file__))
    if not ideas_file_path:
        ideas_file_path = os.path.join(base_dir, "genres", "STORY_IDEAS.md")
    if not output_json_path:
        fixtures_dir = os.path.join(base_dir, "fixtures")
        os.makedirs(fixtures_dir, exist_ok=True)
        output_json_path = os.path.join(fixtures_dir, "story_matrix.json")

    with open(ideas_file_path, "r", encoding="utf-8") as f:
        content = f.read()

    stories = extract_stories_from_markdown(content)

    with open(output_json_path, "w", encoding="utf-8") as f:
        json.dump(stories, f, indent=2)

    return stories


def load_story_matrix(genre_id: Optional[str] = None) -> List[Dict[str, Any]]:
    """Loads extracted story matrix from JSON fixture (extracting if missing)."""
    base_dir = os.path.dirname(os.path.abspath(__file__))
    fixture_path = os.path.join(base_dir, "fixtures", "story_matrix.json")

    if not os.path.exists(fixture_path):
        stories = extract_and_save_fixtures(output_json_path=fixture_path)
    else:
        with open(fixture_path, "r", encoding="utf-8") as f:
            stories = json.load(f)

    if genre_id:
        stories = [s for s in stories if s["genre_id"] == genre_id]

    return stories


if __name__ == "__main__":
    stories = extract_and_save_fixtures()
    print(f"Extracted {len(stories)} stories across all genres into fixtures/story_matrix.json")
def get_story_prompt(genre_id: str, story_query: Any) -> Optional[Dict[str, Any]]:
    """Retrieves a story dictionary for a given genre and query (index or title substring).

    # Display counts per genre
    counts: Dict[str, int] = {}
    for s in stories:
        counts[s["genre_id"]] = counts.get(s["genre_id"], 0) + 1
    Args:
        genre_id: The genre identifier (e.g. 'open_line', 'one_room_mystery').
        story_query: Either an integer (1-based index) or a string matching index or title.

    for g, count in sorted(counts.items()):
        print(f"  - {g}: {count} stories")
    Returns:
        Dict with 'genre_id', 'idea_index', 'title', 'prompt', 'category_tag', or None if not found.
    """
    matrix = load_story_matrix(genre_id=genre_id)
    if not matrix:
        return None

    query_str = str(story_query).strip()

    # 1. Try matching by integer index
    try:
        idx = int(query_str)
        for s in matrix:
            if s.get("idea_index") == idx:
                return s
    except ValueError:
        pass

    # 2. Try exact title match (case-insensitive)
    for s in matrix:
        if s.get("title", "").strip().lower() == query_str.lower():
            return s

    # 3. Try title substring match (case-insensitive)
    for s in matrix:
        if query_str.lower() in s.get("title", "").lower():
            return s

    # 4. Try prompt keyword match (case-insensitive)
    for s in matrix:
        if query_str.lower() in s.get("prompt", "").lower():
            return s

    return None


def format_script_writer_command(genre_id: str, prompt: str, auto_complete: bool = True, output_dir: Optional[str] = None) -> str:
    """Generates the copy-pasteable CLI command to run the script writer tool with this prompt."""
    escaped_prompt = prompt.replace('"', '\\"')
    auto_flag = " --auto-complete" if auto_complete else ""
    out_flag = f' --output-dir "{output_dir}"' if output_dir else ""
    return f'./scripts/writer/.venv/bin/python scripts/writer/main.py --genre {genre_id} --prompt "{escaped_prompt}"{auto_flag}{out_flag}'


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Extract and retrieve story prompts from STORY_IDEAS.md for the script writer tool.")
    parser.add_argument("--genre", type=str, default=None, help="Genre ID (e.g. 'open_line', 'one_room_mystery')")
    parser.add_argument("--story", "--idea", type=str, default=None, help="Story title or index keyword (e.g. 'Sixty Hertz' or '1')")
    parser.add_argument("--index", type=int, default=None, help="Story 1-based index within genre")
    parser.add_argument("--print-prompt", action="store_true", help="Print ONLY the raw story prompt to stdout (for shell piping/substitution)")
    parser.add_argument("--print-command", action="store_true", help="Print the full executable CLI command to run main.py")
    parser.add_argument("--save-prompt", type=str, default=None, help="Save the extracted prompt text to a file")
    parser.add_argument("--list", action="store_true", help="List all story titles and indices for the genre")
    parser.add_argument("--extract", action="store_true", help="Force re-extraction of STORY_IDEAS.md to fixtures/story_matrix.json")
    parser.add_argument("--json", action="store_true", help="Output result as JSON")

    args = parser.parse_args()

    # Re-extraction mode
    if args.extract or (not args.genre and not args.story and not args.index and not args.list):
        stories = extract_and_save_fixtures()
        print(f"Extracted {len(stories)} stories across all genres into fixtures/story_matrix.json")
        counts: Dict[str, int] = {}
        for s in stories:
            counts[s["genre_id"]] = counts.get(s["genre_id"], 0) + 1
        for g, count in sorted(counts.items()):
            print(f"  - {g}: {count} stories")
        return

    # List mode
    if args.list:
        stories = load_story_matrix(genre_id=args.genre)
        if not stories:
            print(f"No stories found for genre '{args.genre}'.")
            return
        print(f"\nAvailable story ideas for genre '{args.genre or 'all'}':")
        for s in stories:
            print(f"  [{s['idea_index']}] {s['title']} ({s.get('category_tag', 'General')})")
            print(f"      Prompt: {s['prompt'][:90]}...")
        print()
        return

    # Query mode
    query = args.index if args.index is not None else args.story
    if not query and args.genre:
        query = 1  # Default to first story if only genre provided

    if args.genre and query:
        story = get_story_prompt(args.genre, query)
        if not story:
            print(f"Error: Story idea '{query}' not found for genre '{args.genre}'.")
            sys.exit(1)

        if args.json:
            print(json.dumps(story, indent=2))
            return

        if args.print_prompt:
            print(story["prompt"])
            return

        if args.print_command:
            cmd = format_script_writer_command(args.genre, story["prompt"])
            print(cmd)
            return

        if args.save_prompt:
            with open(args.save_prompt, "w", encoding="utf-8") as pf:
                pf.write(story["prompt"] + "\n")
            print(f"Saved prompt to {args.save_prompt}")
            return

        # Default human-readable output
        print("=" * 80)
        print(f"  📖 Story Idea: [{story['idea_index']}] {story['title']} (Genre: {args.genre})")
        print(f"  Category: {story.get('category_tag', 'General')}")
        print("=" * 80)
        print("\nPrompt:")
        print(story["prompt"])
        print("\nDirect Script Writer Command:")
        print(f'./scripts/writer/.venv/bin/python scripts/writer/main.py --genre {args.genre} --story "{story["title"]}" --auto-complete\n')


if __name__ == "__main__":
    main()
