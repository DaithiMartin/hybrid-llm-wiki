import json
import os
import time
import fitz  # This is the import name for PyMuPDF
from google import genai
from dotenv import load_dotenv
from schema import KnowledgeGraphExtraction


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
    Sends the request to the Gemini API using Structured Outputs.
    """
    print("Calling Gemini API for extraction...")

    try:
        client = genai.Client()
    except Exception as e:
        print(f"Failed to initialize Gemini Client. Error: {e}")
        return ""

    entities_str = json.dumps(known_entities, indent=2)

    prompt = f"""You are an expert forestry data architect and regulatory analyst working with the CSKT Forest Management Plan.

Your task is to read a chunk of the Forest Plan and extract a structured knowledge base.

### Instructions:
1. Read the text provided in the <source_text> tags. Pay strict attention to the [PAGE X START] markers.
2. Identify the core entities mentioned (e.g., physical areas, policies, wildlife, or cultural concepts).
3. Check the <known_entities> list. Update existing entities with new rules, or create new ones.
4. Extract specific rules, assigning them to the correct category and determining their Tribal cultural significance.
5. Detail the relationships between entities, explaining the ecological or management context.
6. Append a strict Obsidian citation to every rule. Format: [[CSKT Forest Management Plan.pdf#page=X]].

### Workflow:
You MUST use the `scratchpad` field in the JSON output to think through the text and map relationships BEFORE populating the `entities` list.

### Constraints:
- DO NOT infer rules or relationships not explicitly stated.
- Ensure all target entities in relationships are formatted as Obsidian links (e.g., [[Target Entity]]).

<known_entities>
{entities_str}
</known_entities>

<source_text>
{text_batch}
</source_text>"""

    for attempt in range(max_retries):
        try:
            response = client.models.generate_content(
                model=model,
                contents=prompt,
                # --- NEW: The Structured Outputs Config ---
                config=genai.types.GenerateContentConfig(
                    temperature=0.1,
                    response_mime_type="application/json",
                    response_schema=KnowledgeGraphExtraction,
                ),
            )

            if response.usage_metadata:
                print(
                    f"  Tokens used -> Prompt: {response.usage_metadata.prompt_token_count} | Output: {response.usage_metadata.candidates_token_count}"
                )

            return response.text

        except Exception as e:
            error_message = str(e)
            if "503" in error_message or "429" in error_message:
                print(
                    f"  [Attempt {attempt + 1}/{max_retries}] API Error: {error_message}"
                )
                if attempt < max_retries - 1:
                    time.sleep(60)
                else:
                    return ""
            else:
                print(f"  API Generation Error: {error_message}")
                return ""

    return ""


def parse_llm_response(api_response: str) -> list[dict]:
    """
    Directly loads the JSON enforced by the Gemini Structured Outputs API.
    """
    if not api_response:
        return []

    try:
        data = json.loads(api_response)
        # We grab just the 'entities' list, ignoring the 'scratchpad' string
        extracted_entities = data.get("entities", [])
        print(
            f"  Successfully parsed {len(extracted_entities)} entities from this batch."
        )
        return extracted_entities
    except Exception as e:
        print(f"  Unexpected parsing error: {e}")
        return []


# ==========================================
# Phase 3: File System Management
# ==========================================


def update_markdown_files(extracted_data: list[dict], output_dir: str):
    """
    Translates the V4 CSKT Schema into highly readable Obsidian Markdown.
    Automatically formats categories into valid Obsidian #tags.
    """
    for item in extracted_data:
        raw_name = item.get("entity_name", "Unknown_Entity")
        safe_name = raw_name.replace("/", "-").replace("\\", "-").replace(":", "-")
        file_path = os.path.join(output_dir, f"{safe_name}.md")

        # --- NEW: Tag Formatting ---
        raw_category = item.get("category", "Uncategorized")
        # Replace spaces and illegal characters with hyphens to make a valid Obsidian tag
        safe_tag = (
            raw_category.replace(" ", "-")
            .replace("/", "-")
            .replace("\\", "-")
            .replace(":", "-")
        )

        cultural_sig = item.get(
            "tribal_cultural_significance", "None explicitly stated."
        )
        exec_summary = item.get("executive_summary", "")
        rules = item.get("rules", [])
        relationships = item.get("relationships", [])

        # Skip if the model didn't extract any actionable data
        if not rules and not relationships and not exec_summary:
            continue

        new_content = ""
        file_exists = os.path.exists(file_path)

        # If it's a brand new file, write the master headers and executive summary first
        if not file_exists:
            new_content += f"# {raw_name}\n\n"
            # --- NEW: Inject the formatted tag ---
            new_content += f"**Category:** #{safe_tag}\n"
            new_content += f"**Tribal Cultural Significance:** {cultural_sig}\n\n"
            new_content += f"### Executive Summary\n{exec_summary}\n\n"

        # Format the Rules
        if rules:
            new_content += "### Extracted Rules & Guidelines\n"
            for rule in rules:
                r_type = rule.get("rule_type", "Rule")
                summary = rule.get("plain_english_summary", "")
                citation = rule.get("citation", "")
                new_content += f"- **[{r_type}]** {summary} {citation}\n"

        # Format the Relationships
        if relationships:
            new_content += "\n### Ecological & Management Relationships\n"
            for rel in relationships:
                target = rel.get("target_entity", "Unknown")
                context = rel.get("connection_context", "")
                new_content += f"- {target}: {context}\n"

        new_content += "\n---\n"  # Visual divider for future appends

        with open(file_path, "a", encoding="utf-8") as f:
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
    page_batches = batch_pages(pages_data, batch_size=12)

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
