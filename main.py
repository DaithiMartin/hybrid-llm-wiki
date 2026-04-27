import json
import os
import re
import time
import fitz  # This is the import name for PyMuPDF
from google import genai
from dotenv import load_dotenv


# ==========================================
# Phase 1: Pre-Processing (PyMuPDF)
# ==========================================


def setup_vault_directory(directory_path: str):
    """Creates the target folder for the Markdown files if it doesn't exist."""
    if not os.path.exists(directory_path):
        os.makedirs(directory_path)
        print(f"Created new Obsidian Vault directory at: {directory_path}")
    else:
        print(f"Using existing Obsidian Vault directory at: {directory_path}")


def extract_text_with_pagination(pdf_path: str) -> list[str]:
    """
    Opens the PDF using PyMuPDF.
    Iterates through each page, prepending '[PAGE {X} START]' to the text.
    Returns a list of strings, where each string is a page's text.
    """
    print(f"Opening PDF: {pdf_path}...")
    pages_data = []

    try:
        # Open the document
        doc = fitz.open(pdf_path)
        total_pages = len(doc)
        print(f"Successfully loaded {total_pages} pages.")

        for page_num in range(total_pages):
            # PyMuPDF is 0-indexed, but humans/Obsidian use 1-indexed pages
            human_page_num = page_num + 1

            # Extract the raw text from the page
            page = doc.load_page(page_num)
            raw_text = page.get_text("text")

            # Inject our spatial marker
            marked_text = f"\n\n[PAGE {human_page_num} START]\n{raw_text}"
            pages_data.append(marked_text)

        doc.close()
        return pages_data

    except Exception as e:
        print(f"Error reading PDF: {e}")
        return []


def batch_pages(pages_data: list[str], batch_size: int = 15) -> list[str]:
    """
    Combines individual page strings into larger chunks.
    This helps the LLM maintain attention over the data.
    """
    batched_chunks = []

    # Iterate through the pages in jumps of `batch_size`
    for i in range(0, len(pages_data), batch_size):
        # Slice the list to get a batch of pages, then join them into one massive string
        batch = "".join(pages_data[i : i + batch_size])
        batched_chunks.append(batch)

    print(
        f"Grouped {len(pages_data)} pages into {len(batched_chunks)} batches for API processing."
    )
    return batched_chunks


# ==========================================
# Phase 2: API Interaction & Parsing
# ==========================================


def call_gemini_api(
    text_batch: str, known_entities: list[str], model: str, max_retries: int = 10
) -> str:
    """
    Formats the master prompt with the current `text_batch` and `known_entities`.
    Sends the request to the Gemini API using the google-genai SDK.
    Includes an automatic retry loop for 503 and 429 server/quota errors.
    """
    print("Calling Gemini API for extraction...")

    # The SDK automatically picks up the GEMINI_API_KEY from your .env file
    try:
        client = genai.Client()
    except Exception as e:
        print(f"Failed to initialize Gemini Client. Is your .env set up? Error: {e}")
        return ""

    # Format our list of known entities into a clean string for the prompt
    entities_str = json.dumps(known_entities, indent=2)

    prompt = f"""You are an expert forestry data architect and regulatory analyst working with tribal and federal forest management plans.

Your task is to read a chunk of a Forest Plan and extract a structured knowledge base of entities, rules, and relationships.

### Instructions:
1. Read the text provided in the <source_text> tags. Pay strict attention to the [PAGE X START] markers.
2. Identify the core entities mentioned. Entities can be physical areas (e.g., "Riparian Management Zone", "Section 4A"), policies (e.g., "Timber Harvesting", "Cultural Resource Protection"), or wildlife/resources (e.g., "Grizzly Bear Habitat").
3. Check the <known_entities> list. If the text adds new rules to an existing entity, update it. If it is a new entity, create it.
4. Extract the specific rules, guidelines, or facts associated with each entity.
5. Identify relationships between entities and format them as Obsidian links (e.g., [[Entity Name]]).
6. Append a strict Obsidian citation to every rule you extract using the preceding page marker. Format: [[Forest_Plan.pdf#page=X]].

### Workflow:
First, you MUST use a <scratchpad> block to think through the text. Map out the entities, find the correct page numbers, and draft the relationships.
Second, output the final data inside <json_data> tags. The data must be a JSON list of objects with the following keys: "entity_name", "summary_bullet_points", "related_entities", "citations".

### Constraints:
- DO NOT infer rules or relationships that are not explicitly stated in the text.
- DO NOT output any conversational filler outside of the <scratchpad> and <json_data> tags.
- DO NOT use any citation format other than [[Forest_Plan.pdf#page=X]].
- STRICT SCRATCHPAD LIMIT: Your <scratchpad> must be highly concise (under 300 words). Do not transcribe the text. Map the entities quickly and move immediately to the JSON output.

### Current Data:
<known_entities>
{entities_str}
</known_entities>

<source_text>
{text_batch}
</source_text>"""

    # --- NEW: The Fault-Tolerant Retry Loop ---
    for attempt in range(max_retries):
        try:
            response = client.models.generate_content(
                model=model,
                contents=prompt,
                config=genai.types.GenerateContentConfig(
                    temperature=0.1,  # Keep it low so the model is deterministic, not creative
                ),
            )

            # Track our context window usage!
            if response.usage_metadata:
                print(
                    f"  Tokens used -> Prompt: {response.usage_metadata.prompt_token_count} | Output: {response.usage_metadata.candidates_token_count}"
                )

            return response.text

        except Exception as e:
            error_message = str(e)

            # Check if the error is a temporary capacity issue (503 or 429)
            if "503" in error_message or "429" in error_message:
                print(
                    f"  [Attempt {attempt + 1}/{max_retries}] API Error: {error_message}"
                )

                if attempt < max_retries - 1:
                    print(
                        "  Server at capacity or rate limit hit. Sleeping for 60 seconds before retrying..."
                    )
                    time.sleep(60)
                else:
                    print(
                        "  Max retries reached. Skipping this batch to prevent infinite looping."
                    )
                    return ""
            else:
                # If it's a different error (like a bad API key), print and fail immediately
                print(f"  API Generation Error: {error_message}")
                return ""

    return ""


def parse_llm_response(api_response: str) -> list[dict]:
    """
    Attempts to extract JSON using XML tags first, then falls back to Markdown.
    Includes built-in debugging for cut-off or hallucinated responses.
    """
    if not api_response:
        return []

    # 1. Try our strict XML tags first
    match = re.search(
        r"<json_data>(.*?)</json_data>", api_response, re.DOTALL | re.IGNORECASE
    )
    json_string = ""

    # We construct the triple-backtick string dynamically to prevent chat UI crashes
    md_ticks = "`" * 3

    if match:
        json_string = match.group(1).strip()
    else:
        # 2. Fallback: Did the model revert to its training bias and use Markdown?
        regex_pattern = md_ticks + r"(?:json)?(.*?)" + md_ticks
        markdown_match = re.search(
            regex_pattern, api_response, re.DOTALL | re.IGNORECASE
        )

        if markdown_match:
            json_string = markdown_match.group(1).strip()
            print(
                "  (Note: Model used Markdown instead of XML tags. Fallback successful.)"
            )
        else:
            print("  Regex Error: Could not find XML or Markdown tags in the response.")
            # 3. Debugger: Print the tail end of the output to see if it got cut off
            print(
                f"\n--- DEBUG: Response Tail (Last 500 chars) ---\n{api_response[-500:]}\n--------------------------------------------\n"
            )
            return []

    try:
        # Failsafe: Strip any lingering markdown ticks if they somehow snuck in
        clean_start = md_ticks + "json"
        if json_string.startswith(clean_start):
            json_string = json_string.replace(clean_start, "", 1)
        if json_string.endswith(md_ticks):
            json_string = json_string[:-3]

        extracted_data = json.loads(json_string.strip())
        print(f"  Successfully parsed {len(extracted_data)} entities from this batch.")
        return extracted_data

    except json.JSONDecodeError as e:
        print(f"  JSON Parsing Error: {e}")
        # Print a snippet of the broken JSON so you can see where the syntax failed
        snippet_length = min(len(json_string), 200)
        print(f"  Snippet of what failed: {json_string[:snippet_length]}...")
        return []
    except Exception as e:
        print(f"  Unexpected parsing error: {e}")
        return []


# ==========================================
# Phase 3: File System Management
# ==========================================


def update_markdown_files(extracted_data: list[dict], output_dir: str):
    """
    Iterates through the extracted entities.
    If 'Entity_Name.md' exists, appends the new rules and citations.
    If it does not exist, creates the file and writes the initial rules.
    """
    for item in extracted_data:
        raw_name = item.get("entity_name", "Unknown_Entity")

        # 1. Sanitize the file name
        # (Obsidian handles spaces fine, but slashes will break file paths)
        safe_name = raw_name.replace("/", "-").replace("\\", "-").replace(":", "-")
        file_path = os.path.join(output_dir, f"{safe_name}.md")

        # 2. Extract the content
        bullets = item.get("summary_bullet_points", [])
        related = item.get("related_entities", [])

        if not bullets:
            continue  # Skip if the model didn't actually extract any facts

        # 3. Format the new block of text
        new_content = ""
        for bullet in bullets:
            new_content += f"- {bullet}\n"

        if related:
            # Join the related [[links]] into a single comma-separated string
            related_str = ", ".join(related)
            new_content += f"\n**Related:** {related_str}\n"

        new_content += (
            "\n---\n"  # Add a visual divider for the next time we append data
        )

        # 4. Write or Append to the file
        file_exists = os.path.exists(file_path)

        # We use "a" (append mode) which creates the file if it doesn't exist,
        # or adds to the bottom if it does.
        with open(file_path, "a", encoding="utf-8") as f:
            if not file_exists:
                # If it's a brand new file, give it a nice Markdown Header first
                f.write(f"# {raw_name}\n\n")

            f.write(new_content)

    print(f"  Updated/Created files for {len(extracted_data)} entities in the vault.")


def update_known_entities_list(
    current_list: list[str], extracted_data: list[dict]
) -> list[str]:
    """
    Extracts the 'entity_name' from the new data and adds any unseen
    entities to the master `current_list`.
    Returns the updated list.
    """
    for item in extracted_data:
        entity_name = item.get("entity_name")
        if entity_name and entity_name not in current_list:
            current_list.append(entity_name)

    return current_list


def load_pipeline_state(state_file_path: str) -> dict:
    """Loads the processing state and known entities from a JSON file."""
    if os.path.exists(state_file_path):
        with open(state_file_path, "r", encoding="utf-8") as f:
            print(f"Loading previous pipeline state from {state_file_path}...")
            return json.load(f)
    # If no file exists, return a fresh state
    return {"processed_batches": [], "known_entities": []}


def save_pipeline_state(state: dict, state_file_path: str):
    """Saves the current processing state and known entities to a JSON file."""
    with open(state_file_path, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=4)


def main():
    """
    The main orchestrator for the LLM Wiki extraction pipeline.
    """
    load_dotenv()

    # Define your paths
    PDF_FILE = "Forest_Plan.pdf"
    VAULT_DIR = "./LLM_Wiki_Vault"
    MODEL = "gemini-3.1-flash-lite-preview"
    STATE_FILE = "pipeline_state.json"

    # 1. Setup Phase
    setup_vault_directory(VAULT_DIR)

    if not os.path.exists(PDF_FILE):
        print(
            f"Error: Could not find {PDF_FILE}. Please drop your PDF into the project folder."
        )
        return

    # 2. Extract and Batch Phase
    pages_data = extract_text_with_pagination(PDF_FILE)
    page_batches = batch_pages(pages_data, batch_size=7)

    # --- NEW: Load our pipeline state ---
    state = load_pipeline_state(STATE_FILE)
    known_entities = state.get("known_entities", [])
    processed_batches = state.get("processed_batches", [])

    # 3. The Autonomous Extraction Loop
    for index, batch in enumerate(page_batches):
        print(f"\n--- Processing batch {index + 1} of {len(page_batches)} ---")

        # --- NEW: Check if we already did this batch ---
        if index in processed_batches:
            print(
                f"  Skipping batch {index + 1} - Already processed according to state file."
            )
            continue

        # Send to Gemini
        raw_response = call_gemini_api(batch, known_entities, MODEL)

        # Parse the JSON
        extracted_data = parse_llm_response(raw_response)

        # Write to Obsidian and update memory
        if extracted_data:
            update_markdown_files(extracted_data, VAULT_DIR)
            known_entities = update_known_entities_list(known_entities, extracted_data)

            # --- NEW: Update and save our state ---
            state["known_entities"] = known_entities
            state["processed_batches"].append(index)
            save_pipeline_state(state, STATE_FILE)
            print("  Pipeline state saved.")
        else:
            print(
                "  Warning: No data extracted (or parsing failed). State not updated for this batch."
            )

    print(f"\nWiki generation complete. Files saved to {VAULT_DIR}")


if __name__ == "__main__":
    main()
