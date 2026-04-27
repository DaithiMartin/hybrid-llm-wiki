# The Hybrid LLM Wiki: Static Document Extraction & Local Querying

A pattern for building a deeply linked, locally queryable knowledge base from a massive, static regulatory document (like a Forest Plan), optimized for consumer hardware and verifiable citations.

This is an architecture document designed for a "Builder-Manager" workflow. You (the Engineer) will write the orchestration code collaboratively with an LLM, retaining full architectural control over the extraction logic, rather than relying on an autonomous coding agent.

## The Core Idea

Standard RAG (Retrieval-Augmented Generation) struggles with dense, deeply interconnected regulatory documents because it fragments context into isolated vectors. Standard RAG "loses the forest for the trees."

The "LLM Wiki" concept solves this by using an LLM to incrementally build a persistent, interconnected web of markdown files. However, the original LLM Wiki pattern is designed for *continuous ingestion* of new, dynamic sources.

For a single, massive, static PDF (like a Forest Plan), we adapt the concept into a **Hybrid Architecture**. The heavy lifting of reading, synthesizing, and mapping relationships is done *once* via a massive cloud model with a giant context window. The output is a localized, fully interconnected Obsidian Vault. The daily querying is then handled privately and freely by a lightweight local LLM running on consumer hardware (e.g., an M1 Mac with 16GB RAM).

This approach separates the computational burden of *discovery* from the daily task of *retrieval*.

## Architecture

There are three primary layers to this system:

**1. The Source of Truth**
The raw, immutable Forest Plan PDF. It dictates all rules, regulations, and geographic boundaries.

**2. The Processing Pipeline (Python + Cloud API)**
A custom-built Python script utilizing `PyMuPDF` and the Gemini API. This layer is responsible for the one-time, offline extraction. It injects page numbers into the raw text, prompts the cloud LLM to discover entities, and parses the resulting JSON to programmatically generate the markdown wiki.

**3. The Interface & Query Layer (Obsidian + Local LLM)**
An Obsidian Vault containing both the generated markdown files and the original PDF. A local model (e.g., Gemma 7B via Ollama) integrates directly into Obsidian via a plugin (like Obsidian Copilot). The local LLM reads the pre-linked markdown files to answer user questions and provides explicit, clickable citations back to the exact page in the PDF.

## Operations (The 3 Phases)

### Phase 1: Pagination & Pre-Processing (Local Python)
LLMs do not inherently understand PDF "pages." To generate verifiable citations, the Python script must first open the PDF and extract the text page by page. It injects a spatial marker (e.g., `[PAGE X START]`) at the top of each page's text string before packaging it for the API.

### Phase 2: Autonomous Discovery & Wiki Generation (Cloud LLM)
The Python script sends the paginated text, along with a rolling list of "Known Entities," to the cloud API.

The API is instructed to act as an autonomous discovery engine. It reads the text and returns structured JSON outlining:
* **New or Existing Entities:** (e.g., "Riparian Management Zone", "Timber Harvesting").
* **Summaries:** Distilled facts or regulations regarding those entities found in the current text chunk.
* **Relationships:** Connections to other entities, formatted strictly as Obsidian links (`[[Entity Name]]`).
* **Citations:** The exact location of the rule, formatted strictly as an Obsidian PDF link (`[[Forest_Plan.pdf#page=X]]`).

The Python script acts as the file system manager, taking this JSON and appending the data to existing markdown files or creating new ones. By the end of the document, you have a fully populated, organically linked wiki.

### Phase 3: End-User Querying (Local LLM + Obsidian)
The generated markdown files and the PDF are placed into an Obsidian Vault. End-users (both technical and non-technical) open Obsidian and use a chat sidebar to ask questions.

Because the heavy lifting of relationship-mapping is already permanently encoded in the markdown files, the local Ollama model does not have to "reason" about distant dependencies. It simply searches the wiki, reads the explicitly linked rules, and synthesizes an answer for the user, passing along the `[[Forest_Plan.pdf#page=X]]` citation so the user can verify the claim with one click.

## Why This Architecture Works

* **Bypasses Hardware Bottlenecks:** An M1 Mac with 16GB of RAM cannot effectively run a multi-step, relationship-extracting agentic loop on an 800-page PDF using a local 8B model. By offloading the massive one-time read to the cloud, the local hardware only has to handle lightweight text retrieval and standard chat generation.
* **Eliminates Comprehension Debt:** By writing the Python orchestration script collaboratively, you retain exact knowledge of how the PDF was chunked, how the regex handles edge cases, and how the file system is managed. There is no "black box" pipeline code.
* **Builds Institutional Trust:** For communities and stakeholders interacting with complex tribal or federal regulations, AI "hallucinations" are unacceptable. This architecture forces the LLM to provide a hardcoded, clickable link to the exact page of the source document for every claim it makes. The AI acts as a deeply knowledgeable librarian, not an oracle.
* **Zero Ongoing Maintenance:** Because the source document is a static Forest Plan, there is no need for continuous linting, logging, or updating. The wiki is compiled once and serves as a permanent knowledge asset.
