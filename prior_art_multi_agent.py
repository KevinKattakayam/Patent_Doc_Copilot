"""Compare an invention with publication records returned by the prior-art search."""

import os
import requests
from typing import Dict, List, Optional
# Optional dotenv
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    # Manual .env loading if dotenv not installed
    import os
    env_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), '.env')
    if os.path.exists(env_path):
        with open(env_path) as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith('#') and '=' in line:
                    key, value = line.split('=', 1)
                    os.environ[key.strip()] = value.strip().strip('"').strip("'")

OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")
LENS_API_KEY = os.getenv("LENS_API_KEY", "")


def call_llm(prompt: str, max_tokens: int = 1000) -> str:
    """Call LLM with /no_think for accurate responses."""
    if not OPENROUTER_API_KEY:
        return ""
    
    full_prompt = prompt + " /no_think"
    
    try:
        response = requests.post(
            "https://openrouter.ai/api/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {OPENROUTER_API_KEY}",
                "Content-Type": "application/json"
            },
            json={
                "model": "qwen/qwen3-8b",
                "messages": [{"role": "user", "content": full_prompt}],
                "max_tokens": max_tokens,
                "temperature": 0.1
            },
            timeout=60
        )
        
        if response.status_code == 200:
            return response.json()["choices"][0]["message"]["content"]
    except Exception as e:
        print(f"   LLM error: {e}")
    
    return ""


def lens_text(entries: List[Dict]) -> str:
    """Prefer English text and fall back to the first available entry."""
    return next(
        (item["text"] for item in entries if item.get("text") and item.get("lang", "").lower() == "en"),
        next((item["text"] for item in entries if item.get("text")), ""),
    )


def search_lens_patents(query: str, size: int = 15) -> List[Dict]:
    """Retrieve publications from the Lens.org API when a token is configured."""
    if not LENS_API_KEY or not query.strip():
        return []

    terms = query[:200]
    search_query = {
        "query": {"bool": {"should": [{"match": {"title": terms}}, {"match": {"abstract": terms}}]}},
        "size": size,
        "include": ["lens_id", "biblio.publication_reference", "biblio.invention_title", "abstract"],
    }
    try:
        response = requests.post(
            "https://api.lens.org/patent/search",
            headers={"Authorization": f"Bearer {LENS_API_KEY}"},
            json=search_query,
            timeout=30,
        )
        response.raise_for_status()
        records = response.json().get("data", [])
    except (requests.RequestException, ValueError) as exc:
        print(f"Lens API error: {exc}")
        return []

    patents = []
    for record in records:
        lens_id = record.get("lens_id")
        if not lens_id:
            continue
        biblio = record.get("biblio") or {}
        reference = biblio.get("publication_reference") or {}
        document_number = reference.get("doc_number")
        publication_number = lens_id
        if document_number:
            publication_number = f"{reference.get('jurisdiction', '')}{document_number}{reference.get('kind', '')}"
        patents.append({
            "patent_number": publication_number,
            "title": lens_text(biblio.get("invention_title") or []) or publication_number,
            "abstract": lens_text(record.get("abstract") or [])[:500],
            "date": reference.get("date", ""),
            "source": "Lens.org",
            "verified": True,
            "link": f"https://www.lens.org/lens/patent/{lens_id}",
        })
    return patents


def analyze_prior_art_with_agents(abstract: str, api_results: Optional[Dict] = None) -> Dict:
    """Compare retrieved publications and optionally add records from Lens.org."""
    api_results = api_results or {}
    confirmed = {
        patent["patent_number"].replace(" ", "").upper(): patent
        for patent in api_results.get("patents_found", [])
        if patent.get("verified") and patent.get("patent_number")
    }
    search_query = " ".join(api_results.get("search_terms_used", [])) or abstract
    for patent in search_lens_patents(search_query):
        confirmed.setdefault(patent["patent_number"].replace(" ", "").upper(), patent)

    patents = list(confirmed.values())
    if patents:
        evidence = "\n".join(
            f"- {p['patent_number']}: {p['title']} — {p.get('abstract', '')[:300]}"
            for p in patents[:12]
        )
        analysis = call_llm(f"""Compare the invention with the patent records below for a researcher.

INVENTION:
{abstract[:1200]}

PUBLICATION RECORDS:
{evidence}

List concrete technical similarities, differences, and details that need manual review.
Cite the supplied publication numbers for each point. If a record only has a title, say
that its technical details need checking. Give up to five bullets. Use only the supplied
records and avoid conclusions about novelty, grant probability, or whether to file.
""", 650)
        summary = analysis or "AI comparison is unavailable. Open the cited publications to compare their technical details."
    else:
        summary = "No publication records could be confirmed for comparison. Try alternative search terms or open the patent database links."

    return {
        "status": "success",
        "analysis_type": "publication_comparison",
        "patents_found": patents,
        "ipc_codes": api_results.get("ipc_codes", []),
        "novelty_score": None,
        "risk_level": None,
        "ipo_assessment": {},
        "recommendation": "",
        "full_analysis": summary,
    }


def format_agent_report(result: Dict) -> str:
    """Format the publication comparison for command-line use."""
    lines = ["Prior-art comparison", result.get("full_analysis", "")]
    for patent in result.get("patents_found", []):
        link = patent.get("url") or patent.get("link") or ""
        lines.append(f"{patent['patent_number']} — {patent['title']} {link}".rstrip())
    return "\n".join(lines)


# Test
if __name__ == "__main__":
    test_abstract = """
    A smart monitoring system for industrial environments comprising:
    sensor units with temperature and vibration sensors,
    a processing hub with machine learning for anomaly detection,
    and an alert module for real-time notifications in manufacturing plants.
    """
    
    from prior_art_checker import check_prior_art

    result = analyze_prior_art_with_agents(test_abstract, check_prior_art(test_abstract))
    print()
    print(format_agent_report(result))
