# PatentDoc Co-Pilot

PatentDoc Co-Pilot is a Streamlit app for drafting an Indian patent specification from an invention description. You can generate and review sections individually, explore prior-art references, create draft figures, and download the specification as a PDF or an editable Word document.

## What you can do

| Feature | Output |
| --- | --- |
| Abstract enhancement | An optional rewrite of your invention description. The active abstract is used for drafting, verification, and export. |
| Specification drafting | Title, field of the invention, background, objects, summary, brief description of the drawings, detailed description, industrial applicability, and claims. Generate and edit any of the nine sections in the app. |
| Prior-art research | Confirmed publication records, unconfirmed leads, available text similarity estimates, and a downloadable report. **Compare Publications** uses OpenRouter and can add Lens.org records when a token is configured. |
| Review and classification | Local checks for section completeness, claim numbering and dependencies, reference numerals, and figure labels. Also includes suggested International Patent Classification (IPC) codes and an optional five-agent CrewAI review. |
| Figures | Mermaid source for block, flowchart, and sequence diagrams, downloadable schematic PNGs, conceptual physical drawings, and prompts for external image generators. |
| Downloads | A PDF and editable DOCX with schematic PNGs generated in the current draft, plus separate plain-text templates for Forms 1, 3, and 5. |

## Run locally

Use Python 3.12, an internet connection, and an OpenRouter API key for the main drafting workflow. The commands below use Bash or Zsh.

```bash
git clone https://github.com/KevinKattakayam/Patent_Doc_Copilot.git
cd Patent_Doc_Copilot

python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt

cp .env.example .env
```

On Windows, create the environment with `py -3.12 -m venv .venv`, activate it in PowerShell with `.\.venv\Scripts\Activate.ps1`, and copy the configuration with `Copy-Item .env.example .env`.

Set `OPENROUTER_API_KEY` in `.env`, then launch the app.

```bash
python -m streamlit run app.py
```

Open [localhost:8501](http://localhost:8501).

### Configuration

| Variable | Purpose |
| --- | --- |
| `QWEN3_PROVIDER` | Defaults to `openrouter`. Set to `huggingface` to route drafting calls through Hugging Face. |
| `OPENROUTER_API_KEY` | Required for OpenRouter drafting, AI prior-art analysis, and CrewAI verification. |
| `HUGGINGFACE_API_KEY` | Hugging Face drafting token. The drafting client also accepts `HF_TOKEN`. |
| `QWEN3_MODEL` | Optional model override for the drafting client. It defaults to `qwen/qwen3-8b` on OpenRouter and `Qwen/Qwen3-8B` on Hugging Face. Leave it unset to use the provider default. |
| `SERPER_API_KEY` | Optional. Adds Google search results to the prior-art search. |
| `LENS_API_KEY` | Optional Lens.org token for database lookups in deep prior-art analysis. |

The optional Google Patents browser search requires Playwright and Chromium.

```bash
python -m pip install playwright
python -m playwright install chromium
```

Keep credentials in `.env` or in your host's secret manager. For a hosted instance, inject the same variable names into the process environment.

## Draft and export

1. Enter a technical description covering the problem, main components or steps, how they work together, and the technical result. Add drawing notes and reference numerals if you have them. Enhance the abstract if helpful, and review it before drafting. Changing the active abstract starts a new draft.
2. Run a prior-art search to retrieve publication records and leads. Use **Compare Publications** for an AI-assisted comparison of confirmed records, or download the report for manual review. Search coverage depends on the enabled providers. Use the database links, including InPASS, to extend your search.
3. Select **Generate ALL Patent Sections** or generate sections individually. Generate claims before drafting the detailed description so it can use them as context.
4. Open **Edit Draft Sections** to revise generated text or write a section yourself. Save each section before switching. Review the reference numerals and figures, then use **Generate PNG Diagrams** to embed schematics in the export. For physical views, prepare and review engineering drawings separately.
5. Check **Draft Consistency Review** under export. It checks the saved text and embedded figure numbering locally. Use **Generate PDF** or **Generate DOCX** and download the draft. Add applicant and inventor names and addresses to generate the plain-text form templates. Save your files before closing the session.

Drafting can send invention text to the configured AI provider. Search and classification can also send excerpts or keywords to external services. Review the provider terms before submitting confidential material. Have a qualified patent professional review the draft, citations, drawings, and forms before filing.

## Run with Docker

Create and configure `.env` as described above. The container receives its settings at runtime.

```bash
docker build -t patentdoc-copilot .
docker run --rm -p 127.0.0.1:8501:8501 --env-file .env patentdoc-copilot
```

## Project structure

| Path | Responsibility |
| --- | --- |
| [app.py](app.py) | Streamlit workflow, draft state, and downloads |
| [llm_runtime.py](llm_runtime.py), [qwen3_api.py](qwen3_api.py) | Model client and provider configuration |
| [generate_claims.py](generate_claims.py), [component_registry.py](component_registry.py) | Claim drafting and reference-numeral context |
| [prior_art_checker.py](prior_art_checker.py), [prior_art_multi_agent.py](prior_art_multi_agent.py) | Prior-art retrieval and analysis |
| [patent_validator.py](patent_validator.py), [patent_verifier.py](patent_verifier.py) | Local checks and CrewAI review |
| [export_to_pdf.py](export_to_pdf.py), [ipo_forms_generator.py](ipo_forms_generator.py) | PDF, DOCX, and form templates |

## Development checks

Run the local regression tests from the repository root.

```bash
python -m unittest test_app_workflow test_patent_consistency test_prior_art_evidence
```

To try the live drafting provider with a sample abstract, configure your key and run `python test_quick.py`. This script makes outbound API calls.
