"""Retrieve prior-art leads, check publication records, and rank matched text."""

import os
import re
import json
import time
import requests
from typing import Dict, List, Optional
from dataclasses import dataclass, field
from enum import Enum
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import quote_plus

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

# API Keys
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")
SERPER_API_KEY = os.getenv("SERPER_API_KEY", "")  # Optional: for Google search

# Debug: confirm key loaded
if OPENROUTER_API_KEY:
    print(f"✅ OpenRouter API key loaded")
else:
    print("⚠️ No OpenRouter API key found - LLM features disabled")

# Try to load sentence transformers for embeddings
try:
    from sentence_transformers import SentenceTransformer, util
    EMBEDDINGS_AVAILABLE = True
except ImportError:
    EMBEDDINGS_AVAILABLE = False
    print("⚠️ sentence_transformers not installed. Using LLM-only similarity.")


class SearchSource(Enum):
    SERPER = "Google Serper"
    EPO = "EPO OPS"
    LENS = "LENS.org"
    LLM = "AI suggestion"
    GOOGLE_PATENTS = "Google Patents"
    PQAI = "PQAI"
    USPTO = "USPTO PatentsView"


@dataclass
class PatentResult:
    patent_number: str
    title: str
    abstract: str = ""
    assignee: str = ""
    date: str = ""
    similarity_score: Optional[float] = None
    source: SearchSource = SearchSource.LLM
    url: str = ""
    verified: bool = False
    ipc_codes: List[str] = field(default_factory=list)
    
    def to_dict(self) -> Dict:
        return {
            "patent_number": self.patent_number,
            "title": self.title,
            "abstract": self.abstract[:300] if self.abstract else "",
            "assignee": self.assignee,
            "date": self.date,
            "similarity_score": self.similarity_score,
            "source": self.source.value,
            "url": self.url,
            "verified": self.verified,
            "ipc_codes": self.ipc_codes
        }


@dataclass
class PriorArtResult:
    patents: List[PatentResult]
    ipc_codes: List[str]
    analysis: str
    recommendations: List[str]
    search_terms: List[str]
    sources_used: List[str]
    

class EnterprisePriorArtSearch:
    """
    Enterprise-grade prior art search combining multiple sources.
    """
    
    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0.0.0"
        })
        
        # Load embedding model if available
        self.embedder = None
        if EMBEDDINGS_AVAILABLE:
            try:
                self.embedder = SentenceTransformer("all-MiniLM-L6-v2", device="cpu")
                print("✅ Semantic embeddings enabled")
            except:
                pass
    
    def search(self, abstract: str, include_indian: bool = True) -> PriorArtResult:
        """
        Comprehensive prior art search.
        
        Args:
            abstract: Invention abstract
            include_indian: Include Indian patent databases
            
        Returns:
            PriorArtResult with publication records, leads, and search details
        """
        if not abstract or len(abstract.strip()) < 30:
            return self._empty_result("Abstract too short")
        
        print("=" * 70)
        print("🔍 ENTERPRISE PRIOR ART SEARCH")
        print("=" * 70)
        
        # Step 1: Extract search terms
        search_terms = self._extract_search_terms(abstract)
        print(f"\n📝 Keywords: {', '.join(search_terms[:8])}")
        
        # Step 2: Multi-source parallel search
        all_patents = []
        sources_used = []
        
        with ThreadPoolExecutor(max_workers=6) as executor:
            futures = {}
            
            # Source 0: Google Patents candidates and publication records (requires Playwright)
            futures[executor.submit(self._search_browser, abstract, search_terms)] = "BROWSER"
            
            # Source 1: PQAI API (open source, best accuracy)
            futures[executor.submit(self._search_pqai, abstract, search_terms)] = "PQAI"
            
            # Source 2: USPTO Open Data
            futures[executor.submit(self._search_uspto, abstract, search_terms)] = "USPTO"
            
            # Source 3: Serper API (if available)
            if SERPER_API_KEY:
                futures[executor.submit(self._search_serper, abstract, search_terms)] = "SERPER"
            
            # Source 4: LENS.org (free patent database)
            futures[executor.submit(self._search_lens, abstract, search_terms)] = "LENS"
            
            # Source 5: LLM-based search (always available)
            futures[executor.submit(self._search_llm, abstract, search_terms)] = "LLM"
            
            for future in as_completed(futures):
                source = futures[future]
                try:
                    patents = future.result()
                    if patents:
                        all_patents.extend(patents)
                        sources_used.append(source)
                        print(f"   ✅ {source}: {len(patents)} patents")
                except Exception as e:
                    print(f"   ⚠️ {source} failed: {e}")
        
        candidates = self._deduplicate(all_patents)
        # Rank the database records before selecting candidates for page lookup.
        if self.embedder:
            self._compute_similarity(abstract, [patent for patent in candidates if patent.verified])
        candidates.sort(key=self._reference_order)
        references = self._verify_patents(candidates[:8])
        confirmed = [patent for patent in references if patent.verified]

        unscored = [patent for patent in confirmed if patent.similarity_score is None]
        if self.embedder:
            self._compute_similarity(abstract, unscored)
        self._llm_similarity(abstract, [patent for patent in unscored if patent.similarity_score is None])
        references.sort(key=self._reference_order)

        if confirmed:
            analysis = f"Found {len(confirmed)} confirmed publication records. Review them against the invention's features."
        elif references:
            analysis = "The search returned leads, but no publication records could be confirmed."
        else:
            analysis = "The available sources returned no references. Try additional keywords or search the patent databases directly."

        return PriorArtResult(
            patents=references,
            ipc_codes=self._get_ipc_codes(abstract),
            analysis=analysis,
            recommendations=[],
            search_terms=search_terms,
            sources_used=sorted(sources_used),
        )

    @staticmethod
    def _reference_order(patent: PatentResult):
        score = patent.similarity_score if patent.similarity_score is not None else -1
        return (not patent.verified, -score, patent.patent_number)

    def _extract_search_terms(self, text: str) -> List[str]:
        """Extract technical keywords using LLM for accuracy."""
        if not OPENROUTER_API_KEY:
            # Fallback: simple extraction
            return self._simple_keyword_extract(text)
        
        prompt = f"""Extract 10 technical keywords from this patent abstract for prior art search.
Focus on: component names, technical terms, domain-specific words.
Exclude generic words like: system, method, device, apparatus, comprising.

ABSTRACT:
{text[:500]}

Return ONLY the keywords, one per line, no numbering:"""

        try:
            response = self._llm_call(prompt, max_tokens=200, temperature=0.1)
            if response:
                keywords = [k.strip() for k in response.split('\n') if k.strip() and len(k.strip()) > 3]
                return keywords[:12]
        except:
            pass
        
        return self._simple_keyword_extract(text)
    
    def _simple_keyword_extract(self, text: str) -> List[str]:
        """
        Simple keyword extraction fallback (no hardcoded stopwords).
        Uses word frequency - works for any domain.
        """
        # Extract all words 4+ chars, count frequency
        words = re.findall(r'\b[a-zA-Z]{4,}\b', text.lower())
        
        from collections import Counter
        counts = Counter(words)
        
        # Return most common words (naturally filters common words by low frequency)
        # The most frequent technical terms will be domain-specific
        return [word for word, _ in counts.most_common(15)]
    
    def _search_serper(self, abstract: str, keywords: List[str]) -> List[PatentResult]:
        """Search using Serper API (Google Search for patents)."""
        if not SERPER_API_KEY:
            return []
        
        patents = []
        query = f"patent {' '.join(keywords[:6])}"
        
        try:
            response = requests.post(
                "https://google.serper.dev/search",
                headers={"X-API-KEY": SERPER_API_KEY, "Content-Type": "application/json"},
                json={"q": query, "num": 20},
                timeout=30
            )
            
            if response.status_code == 200:
                data = response.json()
                
                for item in data.get("organic", []):
                    title = item.get("title", "")
                    link = item.get("link", "")
                    snippet = item.get("snippet", "")
                    
                    # Extract patent number from URL or title
                    pn_match = re.search(r'(US\d{7,}[AB]?\d*|EP\d{7}|WO\d{10,}|CN\d{9})', link + title)
                    if pn_match:
                        patents.append(PatentResult(
                            patent_number=pn_match.group(1),
                            title=title[:100],
                            abstract=snippet[:300],
                            source=SearchSource.SERPER,
                            url=link
                        ))
        except Exception as e:
            print(f"   Serper error: {e}")
        
        return patents[:10]
    
    def _search_browser(self, abstract: str, keywords: List[str]) -> List[PatentResult]:
        """
        Browser-based Google Patents search using Playwright.
        Requires: pip install playwright && playwright install chromium
        """
        try:
            from browser_patent_search import search_patents_browser
        except ImportError:
            return []  # Graceful fallback if module not available
        
        # Use abstract excerpt + domain keywords for more relevant results
        # Extract first sentence for core invention description
        first_sentence = abstract.split('.')[0].strip() if '.' in abstract else abstract[:80]
        
        # Clean the query - remove special characters that break search
        clean_query = re.sub(r'[^\w\s]', ' ', first_sentence)
        clean_query = ' '.join(clean_query.split())[:80]  # Max 80 chars
        
        # Build precise query with core invention description
        query = clean_query
        
        try:
            results = search_patents_browser(query, max_results=15)
            
            if not results:
                return []
            
            # Use LLM to filter relevant patents (works for ANY domain)
            patents = self._filter_relevant_patents(abstract, results)
            
            if patents:
                print(f"   ✅ BROWSER: {len(patents)} RELEVANT patents found")
            
            return patents
            
        except Exception as e:
            # Playwright not installed or browser failed
            return []
    
    def _search_pqai(self, abstract: str, keywords: List[str]) -> List[PatentResult]:
        """
        Search using PQAI API (Project PQAI - Open Source Patent Search).
        PQAI is a free, open-source AI-powered patent search tool.
        """
        patents = []
        query = " ".join(keywords[:8])
        
        try:
            # PQAI API endpoint (open source)
            url = "https://api.projectpq.ai/search/102"
            
            response = requests.post(
                url,
                json={
                    "q": query,
                    "n": 15,
                    "type": "patent",
                    "after": "2000-01-01"
                },
                headers={"Content-Type": "application/json"},
                timeout=45
            )
            
            if response.status_code == 200:
                data = response.json()
                
                for item in data.get("results", [])[:15]:
                    pn = item.get("publication_number", "")
                    if pn:
                        patents.append(PatentResult(
                            patent_number=pn,
                            title=item.get("title", "")[:100],
                            abstract=item.get("abstract", "")[:500],
                            assignee=item.get("assignee", ""),
                            date=item.get("publication_date", ""),
                            source=SearchSource.PQAI,
                            url=f"https://patents.google.com/patent/{pn}",
                            verified=True
                        ))
                
                print(f"   ✅ PQAI: {len(patents)} patents found")
                
        except Exception as e:
            print(f"   ⚠️ PQAI error: {e}")
            # Try alternative PQAI endpoint
            try:
                alt_url = f"https://www.projectpq.ai/api/search?q={quote_plus(query)}&n=10"
                response = self.session.get(alt_url, timeout=30)
                if response.status_code == 200:
                    pn_matches = re.findall(
                        r'(US\d{7,}[AB]?\d*|EP\d{7,}|WO\d{10,}|CN\d{9,})',
                        response.text
                    )
                    for pn in list(set(pn_matches))[:10]:
                        patents.append(PatentResult(
                            patent_number=pn,
                            title=f"Patent {pn}",
                            source=SearchSource.PQAI,
                            url=f"https://patents.google.com/patent/{pn}"
                        ))
            except:
                pass
        
        return patents[:12]
    
    def _search_uspto(self, abstract: str, keywords: List[str]) -> List[PatentResult]:
        """
        Search USPTO PatentsView API (Open Data, free).
        PatentsView provides free access to USPTO patent data.
        """
        patents = []
        
        try:
            # USPTO PatentsView API (free, open data)
            query = "+".join(keywords[:5])
            url = f"https://api.patentsview.org/patents/query"
            
            # Build query
            params = {
                "q": json.dumps({
                    "_text_any": {"patent_abstract": " ".join(keywords[:6])}
                }),
                "f": json.dumps([
                    "patent_number", "patent_title", "patent_abstract",
                    "patent_date", "assignee_organization"
                ]),
                "o": json.dumps({"per_page": 15})
            }
            
            response = requests.get(url, params=params, timeout=45)
            
            if response.status_code == 200:
                data = response.json()
                
                for item in data.get("patents", [])[:15]:
                    pn = item.get("patent_number", "")
                    if pn:
                        # Format as US patent number
                        pn_formatted = f"US{pn}" if not pn.startswith("US") else pn
                        
                        assignees = item.get("assignees", [])
                        assignee = assignees[0].get("assignee_organization", "") if assignees else ""
                        
                        patents.append(PatentResult(
                            patent_number=pn_formatted,
                            title=item.get("patent_title", "")[:100],
                            abstract=item.get("patent_abstract", "")[:500],
                            assignee=assignee,
                            date=item.get("patent_date", ""),
                            source=SearchSource.USPTO,
                            url=f"https://patents.google.com/patent/{pn_formatted}",
                            verified=True
                        ))
                
                print(f"   ✅ USPTO: {len(patents)} patents found")
                
        except Exception as e:
            print(f"   ⚠️ USPTO error: {e}")
        
        return patents[:12]
    
    def _search_lens(self, abstract: str, keywords: List[str]) -> List[PatentResult]:
        """Search LENS.org (free patent database)."""
        patents = []
        query = quote_plus(" ".join(keywords[:5]))
        
        try:
            # LENS.org search
            url = f"https://www.lens.org/lens/search/patent/list?q={query}&n=20"
            response = self.session.get(url, timeout=30)
            
            if response.status_code == 200:
                # Extract patent numbers from response
                pn_matches = re.findall(
                    r'(US\d{7,}[AB]?\d*|EP\d{7,}|WO\d{10,}|CN\d{9,})',
                    response.text
                )
                
                for pn in list(set(pn_matches))[:10]:
                    patents.append(PatentResult(
                        patent_number=pn,
                        title=f"Patent {pn}",
                        source=SearchSource.LENS,
                        url=f"https://www.lens.org/lens/patent/{pn}"
                    ))
        except Exception as e:
            print(f"   LENS error: {e}")
        
        return patents
    
    def _search_llm(self, abstract: str, keywords: List[str]) -> List[PatentResult]:
        """
        Enhanced LLM-based patent search with STRICT domain matching.
        Ensures only relevant patents in the same technical field are returned.
        """
        if not OPENROUTER_API_KEY:
            return []
        
        all_patents = []
        
        # Extract the core technology domain first
        domain = self._extract_domain(abstract)
        
        # Strategy 1: Domain-specific search with strict constraints
        prompt1 = f"""You are a patent examiner doing a prior art search.

INVENTION ABSTRACT:
{abstract[:500]}

TECHNICAL DOMAIN: {domain}

TASK: Find 8 REAL patents that are technically similar to this invention.

CRITICAL REQUIREMENTS:
1. Patents MUST be in the SAME technical domain: {domain}
2. Patents MUST have similar technical features (not just keywords)
3. Only list patent numbers that ACTUALLY EXIST
4. Each patent should describe similar technology to the invention

⚠️ DO NOT list patents from unrelated domains (e.g., don't list pharmaceutical patents for a water filter invention)

Format (pipe-separated):
US[NUMBER] | [TITLE describing the technology] | [COMPANY] | [YEAR]

Example for water purification:
US10239752B2 | Multi-stage water filtration with UV treatment | Pentair Inc | 2019
US9902632B1 | Nanofiber membrane for water purification | 3M Company | 2018

List 8 relevant patents:"""
        
        try:
            response = self._llm_call(prompt1, max_tokens=1500, temperature=0.1)
            if response:
                patents = self._parse_patent_response(response, domain)
                all_patents.extend(patents)
                print(f"   ✅ LLM-1 (domain-specific): {len(patents)} patents")
        except Exception as e:
            print(f"   LLM-1 error: {e}")
        
        # Strategy 2: Component-specific search
        key_components = ", ".join(keywords[:5])
        prompt2 = f"""Find 5 more REAL patents related to these specific components:

COMPONENTS: {key_components}
DOMAIN: {domain}

Only list patents that actually exist and are in the {domain} domain.

Format: PATENT_NUMBER | TITLE | COMPANY

List 5 patents:"""
        
        try:
            response = self._llm_call(prompt2, max_tokens=800, temperature=0.15)
            if response:
                patents = self._parse_patent_response(response, domain)
                all_patents.extend(patents)
                print(f"   ✅ LLM-2 (components): {len(patents)} patents")
        except Exception as e:
            print(f"   LLM-2 error: {e}")
        
        # Deduplicate
        seen = set()
        unique = []
        for p in all_patents:
            if p.patent_number not in seen:
                seen.add(p.patent_number)
                unique.append(p)
        
        return unique[:12]
    
    def _extract_domain(self, abstract: str) -> str:
        """Extract the technical domain from abstract using LLM."""
        prompt = f"""What is the primary technical domain of this invention? Answer in 3-5 words.

ABSTRACT: {abstract[:300]}

Domain (e.g., "water purification systems", "automotive sensors", "medical imaging"):"""
        
        try:
            response = self._llm_call(prompt, max_tokens=30, temperature=0.1)
            if response:
                return response.strip()[:50]
        except:
            pass
        
        # Fallback: extract from keywords
        words = abstract.lower().split()[:20]
        if any(w in words for w in ['water', 'purification', 'filter']):
            return "water purification systems"
        elif any(w in words for w in ['sensor', 'monitoring', 'iot']):
            return "sensor and monitoring systems"
        
        return "general technology"
    
    def _parse_patent_response(self, response: str, domain: str = "") -> List[PatentResult]:
        """Parse LLM response to extract patent information with domain validation."""
        patents = []
        
        for line in response.split('\n'):
            # Try pipe-separated format
            if '|' in line:
                parts = [p.strip() for p in line.split('|')]
                pn_match = re.search(r'(US\d+[AB]?\d*|EP\d+[AB]?\d*|WO\d+[AB]?\d*|CN\d+[AB]?|JP\d+[AB]?)', parts[0])
                if pn_match:
                    title = parts[1][:100] if len(parts) > 1 else ""
                    
                    # Skip if title doesn't seem related to domain (basic filter)
                    if domain and title:
                        domain_words = set(domain.lower().split())
                        title_words = set(title.lower().split())
                        # Require at least 1 word overlap for relevance
                        if not domain_words.intersection(title_words) and len(title) > 30:
                            # Check for related technical terms
                            related_terms = self._get_related_terms(domain)
                            if not any(t in title.lower() for t in related_terms):
                                continue  # Skip unrelated patent
                    
                    patents.append(PatentResult(
                        patent_number=pn_match.group(1),
                        title=title,
                        assignee=parts[2][:50] if len(parts) > 2 else "",
                        date=parts[3][:10] if len(parts) > 3 else "",
                        source=SearchSource.LLM,
                        url=f"https://patents.google.com/patent/{pn_match.group(1)}"
                    ))
            else:
                # Try extracting patent numbers directly
                pn_match = re.search(r'(US\d{7,}[AB]?\d*|EP\d{7,}[AB]?\d*|WO\d{9,}|CN\d{9,})', line)
                if pn_match:
                    patents.append(PatentResult(
                        patent_number=pn_match.group(1),
                        title=f"Patent {pn_match.group(1)}",
                        source=SearchSource.LLM,
                        url=f"https://patents.google.com/patent/{pn_match.group(1)}"
                    ))
        
        return patents
    
    def _filter_relevant_patents(self, invention_abstract: str, patents: List[Dict]) -> List[PatentResult]:
        """
        Use LLM to filter patents that are semantically relevant to the invention.
        Works for ANY domain without hardcoded keywords.
        """
        if not OPENROUTER_API_KEY or not patents:
            # Fallback: return all patents if LLM not available
            return [
                PatentResult(
                    patent_number=p.get("patent_number", ""),
                    title=p.get("title", "")[:100],
                    abstract=p.get("abstract", "")[:300],
                    assignee=p.get("assignee", ""),
                    source=SearchSource.GOOGLE_PATENTS,
                    url=p.get("url", ""),
                    verified=bool(p.get("verified"))
                ) for p in patents[:8]
            ]
        
        # Build patent list for LLM
        patent_list = "\n".join([
            f"{i+1}. {p.get('patent_number', '')}: {p.get('title', '')[:60]}"
            for i, p in enumerate(patents[:12])
        ])
        
        prompt = f"""You are a patent examiner. Identify which patents are TECHNICALLY RELEVANT to this invention.

INVENTION:
{invention_abstract[:400]}

PATENTS FOUND:
{patent_list}

A patent is RELEVANT if it:
- Is in the SAME technical field/domain
- Addresses similar problems or uses similar technology
- Could be prior art that might affect patentability

A patent is NOT RELEVANT if it:
- Is in a completely different field (e.g., medical for a water filter invention)
- Solves unrelated problems
- Uses unrelated technology

List ONLY the numbers of RELEVANT patents (comma-separated).
Example: 1, 3, 5, 7

Relevant patents:"""

        try:
            response = self._llm_call(prompt, max_tokens=100, temperature=0.1)
            if response:
                # Parse LLM response to get relevant patent indices
                relevant_indices = set()
                for num in re.findall(r'\d+', response):
                    idx = int(num) - 1
                    if 0 <= idx < len(patents):
                        relevant_indices.add(idx)
                
                # Filter patents
                filtered = []
                for i, p in enumerate(patents):
                    if i in relevant_indices:
                        filtered.append(PatentResult(
                            patent_number=p.get("patent_number", ""),
                            title=p.get("title", "")[:100],
                            abstract=p.get("abstract", "")[:300],
                            assignee=p.get("assignee", ""),
                            source=SearchSource.GOOGLE_PATENTS,
                            url=p.get("url", ""),
                            verified=bool(p.get("verified"))
                        ))
                
                return filtered if filtered else [
                    PatentResult(
                        patent_number=patents[0].get("patent_number", ""),
                        title=patents[0].get("title", "")[:100],
                        abstract=patents[0].get("abstract", "")[:300],
                        source=SearchSource.GOOGLE_PATENTS,
                        url=patents[0].get("url", ""),
                        verified=bool(patents[0].get("verified"))
                    )
                ]
        except Exception as e:
            print(f"   LLM filter error: {e}")
        
        # Fallback: return first few patents
        return [
            PatentResult(
                patent_number=p.get("patent_number", ""),
                title=p.get("title", "")[:100],
                abstract=p.get("abstract", "")[:300],
                source=SearchSource.GOOGLE_PATENTS,
                url=p.get("url", ""),
                verified=bool(p.get("verified"))
            ) for p in patents[:5]
        ]
    
    def _get_related_terms(self, domain: str) -> List[str]:
        """Get related technical terms for a domain."""
        domain_lower = domain.lower()
        
        if 'water' in domain_lower or 'purification' in domain_lower or 'filter' in domain_lower:
            return ['water', 'filter', 'purification', 'membrane', 'uv', 'sterilization', 'treatment', 'filtration']
        elif 'sensor' in domain_lower or 'monitoring' in domain_lower:
            return ['sensor', 'monitor', 'detection', 'measure', 'iot', 'wireless']
        elif 'medical' in domain_lower or 'health' in domain_lower:
            return ['medical', 'health', 'therapy', 'diagnostic', 'treatment', 'patient']
        
        return []
    
    def _get_domain_words(self, abstract: str) -> List[str]:
        """
        Extract core domain words from abstract for strict matching.
        These words MUST appear in a patent for it to be considered relevant.
        """
        abstract_lower = abstract.lower()
        
        # Domain-specific word sets
        domain_words = []
        
        # Water/filtration domain
        if any(w in abstract_lower for w in ['water', 'purification', 'filtration', 'aqua']):
            domain_words.extend(['water', 'filter', 'purification', 'filtration', 'membrane', 
                                 'treatment', 'purifier', 'sterilization', 'uv', 'clean'])
        
        # Sensor/IoT domain
        if any(w in abstract_lower for w in ['sensor', 'monitoring', 'iot', 'detect']):
            domain_words.extend(['sensor', 'monitor', 'detection', 'iot', 'wireless', 'smart'])
        
        # Medical domain
        if any(w in abstract_lower for w in ['medical', 'patient', 'health', 'therapy']):
            domain_words.extend(['medical', 'patient', 'health', 'therapy', 'diagnostic'])
        
        # Nanofiber/materials
        if 'nanofiber' in abstract_lower or 'nano' in abstract_lower:
            domain_words.extend(['nanofiber', 'nano', 'membrane', 'fiber', 'material'])
        
        # UV/sterilization
        if 'uv' in abstract_lower or 'steriliz' in abstract_lower:
            domain_words.extend(['uv', 'sterilization', 'ultraviolet', 'disinfect', 'germicidal'])
        
        # Remove duplicates and return
        return list(set(domain_words))
    
    def _deduplicate(self, patents: List[PatentResult]) -> List[PatentResult]:
        """Remove duplicate patents, keeping the one with most information."""
        seen = {}
        for p in patents:
            key = p.patent_number.replace(" ", "").upper()
            existing = seen.get(key)
            if existing is None or (p.verified, len(p.abstract)) > (existing.verified, len(existing.abstract)):
                seen[key] = p
        return list(seen.values())
    
    def _compute_similarity(self, abstract: str, patents: List[PatentResult]) -> List[PatentResult]:
        """Compute semantic similarity using embeddings."""
        if not self.embedder or not patents:
            return patents
        
        try:
            # Embed the invention abstract
            inv_embedding = self.embedder.encode(abstract, convert_to_tensor=True)
            
            for patent in patents:
                # Use abstract if available, else title
                text = patent.abstract if patent.abstract else patent.title
                if text:
                    pat_embedding = self.embedder.encode(text, convert_to_tensor=True)
                    similarity = util.cos_sim(inv_embedding, pat_embedding).item()
                    patent.similarity_score = max(0, min(100, similarity * 100))
        except Exception as e:
            print(f"   Embedding error: {e}")
        
        return patents
    
    def _llm_similarity(self, abstract: str, patents: List[PatentResult]) -> List[PatentResult]:
        """
        Compute semantic similarity using LLM.
        Works for ANY domain - no keyword-based logic.
        """
        if not OPENROUTER_API_KEY or not patents:
            return patents
        
        # Build numbered list for clear parsing
        patent_list = "\n".join([
            f"{i + 1}. {p.title or p.patent_number} — {p.abstract[:250]}"
            for i, p in enumerate(patents[:10])
        ])
        
        prompt = f"""Compare this invention with each patent and rate technical similarity (0-100).

INVENTION:
{abstract[:400]}

PATENTS TO COMPARE:
{patent_list}

Scoring guide:
- 90-100: Very similar descriptions
- 70-89: Very similar, major overlap in features
- 50-69: Related technology, some overlap
- 30-49: Same field but different approach
- 10-29: Loosely related
- 0-9: Unrelated

Respond with ONLY numbers, one per line, in order:
1: [score]
2: [score]
...

Example response:
1: 75
2: 45
3: 82"""

        try:
            response = self._llm_call(prompt, max_tokens=200, temperature=0.1)
            if response:
                # Parse scores by line number
                scores = {}
                for line in response.strip().split('\n'):
                    match = re.fullmatch(r'\s*(\d+)\s*[:\-\.]\s*(\d+)\s*%?\s*', line)
                    if match:
                        idx = int(match.group(1)) - 1
                        score = min(100, max(0, int(match.group(2))))
                        scores[idx] = score
                
                # Apply scores to patents
                for i, patent in enumerate(patents[:10]):
                    if i in scores:
                        patent.similarity_score = scores[i]
                
        except Exception as e:
            print(f"   LLM similarity error: {e}")
        
        return patents
    
    def _verify_patents(self, patents: List[PatentResult]) -> List[PatentResult]:
        """Verify patents by fetching real data from Google Patents."""
        verified = []
        
        for patent in patents:
            if patent.verified and patent.abstract:
                verified.append(patent)
                continue
            try:
                url = f"https://patents.google.com/patent/{patent.patent_number}"
                response = self.session.get(url, timeout=15)
                
                if response.status_code == 200:
                    from bs4 import BeautifulSoup
                    soup = BeautifulSoup(response.text, 'html.parser')
                    
                    # Extract title
                    title_elem = soup.find('meta', {'name': 'DC.title'})
                    title = title_elem.get("content", "").strip() if title_elem else ""
                    if title:
                        patent.title = title[:100]
                        abstract_elem = soup.find('meta', {'name': 'DC.description'})
                        abstract = abstract_elem.get("content", "") if abstract_elem else ""
                        patent.abstract = abstract[:500]
                        contrib_elem = soup.find('meta', {'name': 'DC.contributor'})
                        patent.assignee = contrib_elem.get("content", "") if contrib_elem else ""
                        patent.verified = True
                        patent.url = url
                        patent.similarity_score = None
            except Exception as exc:
                print(f"Publication lookup failed for {patent.patent_number}: {exc}")
            
            verified.append(patent)
            time.sleep(0.5)  # Rate limiting
        
        return verified
    
    def _get_ipc_codes(self, abstract: str) -> List[str]:
        """Get IPC codes using LLM."""
        if not OPENROUTER_API_KEY:
            return []
        
        prompt = f"""Identify 5 IPC codes for this invention:

{abstract[:400]}

Format: CODE - Description
Example: G06F 17/00 - Data processing"""

        try:
            response = self._llm_call(prompt, max_tokens=300, temperature=0.1)
            if response:
                codes = re.findall(r'([A-H]\d{2}[A-Z]?\s*\d+/\d+)', response)
                return list(set(codes[:5]))
        except:
            pass
        
        return []
    
    def _llm_call(self, prompt: str, max_tokens: int = 500, temperature: float = 0.2) -> Optional[str]:
        """Make LLM API call."""
        try:
            response = requests.post(
                "https://openrouter.ai/api/v1/chat/completions",
                headers={
                    "Authorization": f"Bearer {OPENROUTER_API_KEY}",
                    "Content-Type": "application/json"
                },
                json={
                    "model": "qwen/qwen3-8b",
                    "messages": [{"role": "user", "content": prompt + " /no_think"}],
                    "max_tokens": max_tokens,
                    "temperature": temperature
                },
                timeout=60
            )
            
            if response.status_code == 200:
                return response.json()["choices"][0]["message"]["content"]
        except:
            pass
        return None
    
    def _empty_result(self, message: str) -> PriorArtResult:
        """Return empty result with error message."""
        return PriorArtResult(
            patents=[],
            ipc_codes=[],
            analysis=message,
            recommendations=["Provide longer abstract"],
            search_terms=[],
            sources_used=[]
        )


def enterprise_prior_art_check(abstract: str) -> Dict:
    """
    Main entry point for enterprise prior art search.
    
    Returns comprehensive prior art analysis.
    """
    searcher = EnterprisePriorArtSearch()
    result = searcher.search(abstract)
    
    return {
        "status": "success",
        "novelty_score": None,
        "risk_level": None,
        "confidence": None,
        "patents_found": [p.to_dict() for p in result.patents],
        "ipc_codes": result.ipc_codes,
        "analysis": result.analysis,
        "recommendations": result.recommendations,
        "search_terms_used": result.search_terms,
        "sources_used": result.sources_used,
        "search_links": {
            "google_patents": f"https://patents.google.com/?q={quote_plus(' '.join(result.search_terms[:5]))}",
            "espacenet": f"https://worldwide.espacenet.com/patent/search?q={quote_plus(' '.join(result.search_terms[:5]))}",
            "inpass_india": "https://iprsearch.ipindia.gov.in/publicsearch"
        }
    }


def format_enterprise_report(results: Dict) -> str:
    """Format the search evidence and comparison for download."""
    if results.get("status") == "error":
        return results.get("message", "Search failed.")

    patents = results.get("patents_found", [])
    confirmed_count = sum(bool(p.get("verified")) for p in patents)
    lines = [
        "Prior-Art Search Report",
        f"Confirmed publication records: {confirmed_count}",
        f"Unconfirmed leads: {len(patents) - confirmed_count}",
    ]
    if results.get("search_terms_used"):
        lines.append(f"Search terms: {', '.join(results['search_terms_used'])}")
    if not patents and results.get("analysis"):
        lines.append(results["analysis"])

    for patent in patents:
        state = "publication confirmed" if patent.get("verified") else "unconfirmed lead"
        score = patent.get("similarity_score")
        similarity = f" · {score:.0f}% text similarity" if score is not None else ""
        lines.append(f"\n{patent['patent_number']} · {state}{similarity}")
        lines.append(patent.get("title", ""))
        if patent.get("source"):
            lines.append(f"Source: {patent['source']}")
        link = patent.get("url") or patent.get("link")
        if link:
            lines.append(link)
        if patent.get("abstract"):
            lines.append(patent["abstract"])

    if results.get("ipc_codes"):
        lines.append(f"\nSuggested IPC codes: {', '.join(results['ipc_codes'])}")
    if results.get("comparison"):
        lines.extend(["\nTechnical Comparison", results["comparison"]])
    if results.get("search_links"):
        lines.append("\nPatent Databases")
        for name, url in results["search_links"].items():
            lines.append(f"{name}: {url}")

    lines.append("\nCompare the cited publications with the invention before making a filing decision.")
    return "\n".join(lines)


# Backward compatibility
check_prior_art = enterprise_prior_art_check
format_prior_art_report = format_enterprise_report


if __name__ == "__main__":
    test_abstract = """A smart water purification system comprising a multi-stage 
    filtration unit with nanofiber mesh, a UV-C sterilization chamber, an IoT-enabled 
    control module for remote monitoring, and a machine learning algorithm for 
    predicting filter replacement based on water quality sensor data."""
    
    print("\n🔍 Testing Enterprise Prior Art Search...\n")
    results = enterprise_prior_art_check(test_abstract)
    print(format_enterprise_report(results))
