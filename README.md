# Forest Plan LLM Wiki Extractor

A robust, autonomous Python data pipeline that translates dense regulatory PDFs (like Tribal and Federal Forest Plans) into a structured, hyperlinked knowledge graph using Google's Gemini API.

The output is a fully formatted Obsidian Markdown vault, complete with bidirectional links and exact page citations, allowing you to instantly navigate complex rules, entities, and relationships.

## 🚀 Features

* **Spatial PDF Processing:** Uses `PyMuPDF` to read documents while injecting strict `[PAGE X START]` spatial markers, ensuring the LLM can generate verifiable citations for every rule it extracts.
* **Intelligent Batching:** Groups pages into optimal context chunks to prevent the LLM from losing attention or suffering from instruction drift.
* **Strict JSON Extraction:** Uses Semantic Fencing (XML tags) and Chain-of-Thought Scratchpads to force the LLM to map relationships *before* generating a strictly formatted JSON payload.
* **Fault-Tolerant Parsing:** Includes a resilient regex parser that catches missing XML tags, handles LLM markdown biases, and gracefully debugs "runaway generations" without crashing the pipeline.
* **Idempotent Obsidian Integration:** Automatically sanitizes file names, dynamically creates new entity files, and appends new rules to existing files using Obsidian's `[[Link]]` syntax.

## 🛠️ Prerequisites

* **Python 3.10+**
* **[uv](https://github.com/astral-sh/uv):** An extremely fast Python package and project manager.
* **Google Gemini API Key:** Generated via Google AI Studio.

## 📦 Installation & Setup

1. **Initialize the environment:**
   Ensure you are in the project root directory, then use `uv` to install the dependencies defined in the `pyproject.toml`:

       uv sync

2. **Configure your API Key:**
   Create a `.env` file in the root directory of the project and add your Gemini API key:

       GEMINI_API_KEY="your_api_key_here"

3. **Add your Source Data:**
   Drop your target PDF into the root directory and ensure it is named `Forest_Plan.pdf` (or update the `PDF_FILE` variable in `main.py` to match your file's name).

## ⚙️ Usage

To run the extraction pipeline, simply execute:

    uv run main.py

### The Process:
1. The script creates an `LLM_Wiki_Vault` folder.
2. It parses the PDF and batches the pages.
3. It sends each batch to the Gemini API (`gemini-2.5-flash-lite`), maintaining a rolling memory of `known_entities`.
4. Extracted rules are appended to Markdown files in real-time.
5. *(Optional)* A built-in rate-limit breather pauses the loop to respect Free Tier API constraints.

## 🏗️ Project Architecture

The pipeline is broken down into three core phases:

* **Phase 1: Pre-Processing (`extract_text_with_pagination`, `batch_pages`)**
  Reads the PDF, injects human-readable page markers, and groups the text into manageable token windows.
* **Phase 2: LLM Extraction (`call_gemini_api`, `parse_llm_response`)**
  Orchestrates the prompt engineering. Uses a dynamically constructed regex parser to safely extract the JSON payload, falling back to markdown block detection if the model drifts from the XML constraints.
* **Phase 3: File System Management (`update_markdown_files`, `update_known_entities_list`)**
  Translates the JSON dictionaries into Obsidian-flavored Markdown. It safely handles file I/O operations by appending data separated by visual dividers (`---`).

## 🧠 Model Selection & Tuning

The script is currently optimized for **`gemini-2.5-flash-lite`** to maximize throughput on the free tier.
* **Batch Size:** Set to `7` pages to accommodate the smaller attention span and output token limits of the Lite model.
* **Pro Models:** If upgrading to `gemini-2.5-pro` for deeper reasoning, you can safely increase the `batch_size` to 15–20 pages and adjust the `time.sleep()` parameters based on your billing tier's rate limits.

## ⚠️ Troubleshooting

* **Regex Error / Cut-off Output:** If the model hits its maximum output token limit (e.g., 65,535 tokens) due to runaway transcription in the `<scratchpad>`, the script will print the last 500 characters of the generation. To fix this, reduce the `batch_size` in `main.py` or tighten the negative constraints in the prompt.
* **429 RESOURCE_EXHAUSTED:** You are hitting API rate limits. Increase the `time.sleep()` duration at the bottom of the `main()` loop.
