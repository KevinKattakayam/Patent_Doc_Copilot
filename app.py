import streamlit as st
import os
import re
from io import BytesIO
from tempfile import TemporaryDirectory, mkdtemp
from urllib.parse import quote_plus

# ------------ PAGE CONFIG (Must be first) ---------------
st.set_page_config(
    page_title="PatentDoc Co-Pilot | IPO Patent Drafting",
    page_icon="📝",
    layout="wide",
    initial_sidebar_state="collapsed"
)

# ------------ PROFESSIONAL CSS STYLING ---------------
st.markdown("""
<style>
    /* Main header styling */
    .main-header {
        background: linear-gradient(135deg, #1E88E5 0%, #1565C0 100%);
        padding: 1.5rem 2rem;
        border-radius: 12px;
        margin-bottom: 2rem;
        color: white;
        text-align: center;
        box-shadow: 0 4px 15px rgba(30, 136, 229, 0.3);
    }
    
    .main-header h1 {
        margin: 0;
        font-size: 2.2rem;
        font-weight: 700;
    }
    
    .main-header p {
        margin: 0.5rem 0 0;
        opacity: 0.9;
        font-size: 1.1rem;
    }
    
    /* Section headers */
    .section-header {
        background: #F0F4F8;
        padding: 0.8rem 1.2rem;
        border-left: 4px solid #1E88E5;
        border-radius: 0 8px 8px 0;
        margin: 1.5rem 0 1rem;
        font-weight: 600;
        color: #1A1A2E;
    }
    
    /* Success boxes */
    .stSuccess {
        background-color: #E8F5E9 !important;
        border-left: 4px solid #4CAF50 !important;
    }
    
    /* Metric cards */
    .metric-card {
        background: white;
        padding: 1rem;
        border-radius: 8px;
        box-shadow: 0 2px 8px rgba(0,0,0,0.1);
        text-align: center;
    }
    
    /* Footer */
    .footer {
        text-align: center;
        padding: 2rem;
        color: #666;
        border-top: 1px solid #eee;
        margin-top: 3rem;
    }
    
    /* Button improvements */
    .stButton > button {
        border-radius: 8px;
        font-weight: 500;
        transition: all 0.3s ease;
    }
    
    .stButton > button:hover {
        transform: translateY(-2px);
        box-shadow: 0 4px 12px rgba(0,0,0,0.15);
    }
    
    /* Hide Streamlit branding */
    #MainMenu {visibility: hidden;}
    footer {visibility: hidden;}
</style>
""", unsafe_allow_html=True)

# ------------ LOCAL MODULE IMPORTS ---------------
from generate_title import generate_title_from_abstract
from generate_claims import generate_claims_from_abstract
from generate_summary import summarize_abstract
from generate_field_of_invention import generate_field_of_invention
from generate_background import generate_background_locally
from generate_detailed_description import generate_detailed_description
from generate_brief_description import generate_brief_description
from component_registry import create_unified_registry, ComponentRegistry
from generate_summary_of_drawings import generate_drawing_descriptions as generate_drawing
from generate_industrial_applicability import generate_industrial_applicability
from generate_objects import generate_objects_of_invention
from ipc_classifier import classify_cpc as classify_ipc
from export_to_pdf import create_patent_pdf, create_patent_docx
from generate_diagrams import generate_all_diagrams, get_figure_descriptions
from patent_drawing_generator import generate_patent_drawings
from patent_image_generator import PatentImageGenerator, extract_components_for_images
from patent_validator import PatentValidator, get_section_checklist, numbered_claims


SPECIFICATION_SECTIONS = {
    "title": "Title",
    "field_of_invention": "Field of the Invention",
    "background": "Background of the Invention",
    "objects_of_invention": "Objects of the Invention",
    "summary": "Summary of the Invention",
    "brief_description": "Brief Description of the Drawings",
    "detailed_description": "Detailed Description of the Invention",
    "industrial_applicability": "Industrial Applicability",
    "claims": "Claims",
}


def new_drawing_directory():
    if "drawing_workspace" not in st.session_state:
        st.session_state.drawing_workspace = TemporaryDirectory(prefix="patentdoc-")
    return mkdtemp(dir=st.session_state.drawing_workspace.name)


def first_claim(claims):
    return next((text for number, text in numbered_claims(claims) if number == 1), None)


def clear_abstract_enhancement():
    for key in ("enhanced_abstract", "enhance_result", "enhancement_source"):
        st.session_state.pop(key, None)


def clear_drawing_workspace():
    workspace = st.session_state.pop("drawing_workspace", None)
    if workspace is not None:
        workspace.cleanup()


def save_draft_section(section_key):
    st.session_state[section_key] = st.session_state.section_editor_text.strip()

# -------------- PROFESSIONAL HEADER ------------------
st.markdown("""
<div class="main-header">
    <h1>📝 PatentDoc Co-Pilot</h1>
    <p>AI-assisted patent drafting for Indian patent applications</p>
</div>
""", unsafe_allow_html=True)

with st.expander("⚠️ Legal Disclaimer & AI Usage Notice", expanded=False):
    st.markdown("""
    Drafting sends invention text to the configured AI provider. Prior-art search and IPC classification can also send invention text or search terms to external services.

    Have a qualified patent professional review the draft, citations, drawings, and forms before filing.
    """)

# ---------------- MAIN INPUT FIELDS ---------------------
abstract = st.text_area("📄 Enter Invention Abstract", height=200, key="raw_abstract").strip()
st.caption("Changing the active abstract starts a new draft. Download any work you want to keep before changing it.")

if st.session_state.get("enhancement_source") != abstract:
    clear_abstract_enhancement()

# Enhance Abstract Button
enhance_clicked = st.button("✨ Enhance to IPO Format", disabled=not abstract,
                            help="Rewrite the invention description as a patent abstract.")

if enhance_clicked and abstract:
    with st.spinner("🔄 Enhancing abstract to IPO format..."):
        try:
            from enhance_abstract import enhance_abstract
            result = enhance_abstract(abstract)
            
            if result["status"] == "success" or result["status"] == "needs_review":
                st.session_state["enhanced_abstract"] = result["enhanced_abstract"]
                st.session_state["enhance_result"] = result
                st.session_state["enhancement_source"] = abstract
            else:
                st.error(f"❌ Enhancement failed: {result.get('message', 'Unknown error')}")
        except Exception as e:
            st.error(f"❌ Error enhancing abstract: {e}")

# Display enhanced abstract if available (persists after rerun)
if st.session_state.get("enhance_result") and st.session_state.get("enhanced_abstract"):
    result = st.session_state["enhance_result"]
    enhanced = st.session_state["enhanced_abstract"]
    
    st.divider()
    st.success(f"✅ Abstract enhanced! ({result.get('word_count', len(enhanced.split()))} words)")
    st.markdown("### ✨ Enhanced IPO Abstract")
    st.code(enhanced, language=None)
    
    # Show validation
    validation = result.get("validation", {})
    if validation.get("in_preferred_range"):
        st.success("✅ Word count in preferred range (50-150)")
    if validation.get("warnings"):
        for w in validation["warnings"]:
            st.warning(f"⚠️ {w}")
    
    # Clear button
    st.button("🔄 Use Original Abstract Instead", on_click=clear_abstract_enhancement)
    st.divider()

# Use enhanced abstract if available
abstract = st.session_state.get("enhanced_abstract") or abstract

# Live validation and export use the same active abstract.
if abstract:
    validation = PatentValidator.validate_abstract(abstract)
    if not validation.is_valid:
        st.error(validation.message)
    elif validation.details:
        st.warning(validation.message)
    else:
        st.success(validation.message)

drawing_summary = st.text_area("🎨 Enter Drawing Summary (optional)", height=150, key="drawing_summary")

# ---------------- APPLICANT/INVENTOR DETAILS (for IPO Forms) --------------------
with st.expander("📋 Applicant & Inventor Details (for IPO Forms 1, 3, 5)", expanded=False):
    st.info("Enter these details to populate the draft form templates.")
    
    col_app, col_inv = st.columns(2)
    
    with col_app:
        st.markdown("**APPLICANT DETAILS**")
        applicant_name = st.text_input("Applicant Name", key="applicant_name", 
                                       placeholder="e.g., John Doe / ABC Technologies Pvt Ltd")
        applicant_address = st.text_area("Applicant Address", key="applicant_address", height=80,
                                         placeholder="Full address including PIN code")
        applicant_nationality = st.selectbox("Nationality", 
                                             ["INDIAN", "FOREIGN"], key="applicant_nationality")
        applicant_category = st.selectbox("Category (for fee calculation)", 
                                          ["NATURAL PERSON", "STARTUP", "SMALL ENTITY", "EDUCATIONAL INSTITUTION", "OTHER"],
                                          key="applicant_category")
    
    with col_inv:
        st.markdown("**INVENTOR DETAILS**")
        same_as_applicant = st.checkbox("Same as Applicant", value=True, key="same_inventor")
        if same_as_applicant:
            inventor_name = applicant_name
            inventor_address = applicant_address
            inventor_nationality = applicant_nationality
            st.text_input("Inventor Name", value=applicant_name or "", disabled=True)
        else:
            inventor_name = st.text_input("Inventor Name", key="inventor_name")
            inventor_address = st.text_area("Inventor Address", key="inventor_address", height=80)
            inventor_nationality = st.selectbox("Inventor Nationality", 
                                                ["INDIAN", "FOREIGN"], key="inventor_nationality")
    
# ----------------- SESSION STATE INIT -------------------
draft_fields = (
    *SPECIFICATION_SECTIONS,
    "summary_drawings", "diagrams", "ipc_result",
    "prior_art_result", "image_prompts",
)
if st.session_state.get("active_abstract") != abstract:
    for key in (*draft_fields, "component_registry", "physical_drawings",
                "programmatic_diagrams", "export_files",
                "filing_forms", "verification_report", "editor_baseline", "section_editor_text"):
        st.session_state.pop(key, None)
    clear_drawing_workspace()
    st.session_state.active_abstract = abstract
for key in draft_fields:
    st.session_state.setdefault(key, "")

# ------------------- PRIOR ART SEARCH -------------------
st.markdown("---")
st.subheader("🔍 Prior-Art Search")
st.caption("Open the cited publications to compare them with your invention. Use InPASS to search Indian publications directly.")

quick_col, review_col = st.columns(2)
with quick_col:
    quick_search = st.button("🔍 Quick Search (API)", disabled=not abstract)
with review_col:
    deep_review = st.button("Compare Publications", disabled=not abstract)

if quick_search or deep_review:
    from prior_art_checker import check_prior_art

    try:
        with st.spinner("Searching for publications..." if quick_search else "Comparing publication records..."):
            if quick_search or not st.session_state.prior_art_result:
                st.session_state.prior_art_result = check_prior_art(abstract)
            if deep_review:
                from prior_art_multi_agent import analyze_prior_art_with_agents

                results = st.session_state.prior_art_result
                comparison = analyze_prior_art_with_agents(abstract, results)
                confirmed = comparison["patents_found"]
                confirmed_ids = {p["patent_number"].replace(" ", "").upper() for p in confirmed}
                leads = [
                    p for p in results["patents_found"]
                    if not p.get("verified") and p["patent_number"].replace(" ", "").upper() not in confirmed_ids
                ]
                st.session_state.prior_art_result = {
                    **results,
                    "patents_found": confirmed + leads,
                    "comparison": comparison["full_analysis"],
                }
    except Exception as e:
        st.error(f"Prior-art review failed: {e}")

if st.session_state.prior_art_result:
    from prior_art_checker import format_prior_art_report

    results = st.session_state.prior_art_result
    patents = results.get("patents_found", [])
    confirmed_count = sum(bool(p.get("verified")) for p in patents)
    st.markdown("### Publication Records")
    st.write(f"Confirmed publication records: {confirmed_count} · Unconfirmed leads: {len(patents) - confirmed_count}")
    if not patents:
        st.info(results.get("analysis") or "The available sources returned no references.")

    for patent in patents:
        state = "Publication confirmed" if patent.get("verified") else "Unconfirmed lead"
        score = patent.get("similarity_score")
        score_label = f" · {score:.0f}% text similarity" if score is not None else ""
        with st.expander(f"{patent.get('patent_number', 'Unknown')} · {state}{score_label}"):
            st.write(patent.get("title", ""))
            st.caption(f"Source: {patent.get('source', 'Unknown')}")
            if patent.get("abstract"):
                st.write(patent["abstract"])
            link = patent.get("url") or patent.get("link") or ""
            if link.startswith(("https://", "http://")):
                st.markdown(f"[🔗 View Patent]({link})")

    if results.get("comparison"):
        with st.expander("Technical Comparison", expanded=True):
            st.markdown(results["comparison"])
    st.download_button(
        "Download Prior-Art Report", format_prior_art_report(results),
        file_name="prior_art_report.txt", mime="text/plain",
    )

    # IPC Codes
    ipc_codes = results.get('ipc_codes', results.get('ipc_codes_suggested', []))
    if ipc_codes:
        st.markdown("### 📋 Suggested IPC Codes")
        st.code(" | ".join(ipc_codes))
    
    # Recommendations
    recommendations = results.get('recommendations', [])
    if recommendations:
        st.markdown("### 💡 Recommendations")
        for rec in recommendations:
            st.markdown(f"• {rec}")
    
    # ==================== MANUAL SEARCH BUTTONS ====================
    st.markdown("---")
    st.markdown("### 🔍 Manual Patent Search (Click to Open)")
    st.info("📌 **Tip:** Use the IPC codes above and keywords from your abstract for best results")
    
    # Generate pre-filled search URLs
    search_terms = results.get('search_terms_used', [])
    query = quote_plus(" ".join(search_terms[:6]) or "patent search")
    
    # Row 1: Official Indian Patent Office
    st.markdown("#### 🇮🇳 Indian Patent Office (IPO)")
    col1, col2 = st.columns(2)
    with col1:
        st.markdown("""
        <a href="https://iprsearch.ipindia.gov.in/publicsearch" target="_blank" style="
            display: block;
            background: linear-gradient(135deg, #FF9933, #138808);
            color: white;
            padding: 15px 20px;
            text-align: center;
            text-decoration: none;
            border-radius: 10px;
            font-weight: bold;
            font-size: 16px;
            margin: 5px 0;
        ">🇮🇳 InPASS - Indian Patent Search</a>
        """, unsafe_allow_html=True)
    with col2:
        st.markdown("""
        <a href="https://ipindia.gov.in/journal-patent.htm" target="_blank" style="
            display: block;
            background: linear-gradient(135deg, #138808, #FF9933);
            color: white;
            padding: 15px 20px;
            text-align: center;
            text-decoration: none;
            border-radius: 10px;
            font-weight: bold;
            font-size: 16px;
            margin: 5px 0;
        ">📰 IPO Patent Journal</a>
        """, unsafe_allow_html=True)
    
    # Row 2: Global Patent Databases
    st.markdown("#### 🌍 Global Patent Databases")
    col1, col2, col3, col4 = st.columns(4)
    with col1:
        st.markdown(f"""
        <a href="https://patents.google.com/?q={query}" target="_blank" style="
            display: block;
            background: #4285F4;
            color: white;
            padding: 12px 10px;
            text-align: center;
            text-decoration: none;
            border-radius: 8px;
            font-weight: bold;
        ">🔍 Google Patents</a>
        """, unsafe_allow_html=True)
    with col2:
        st.markdown(f"""
        <a href="https://worldwide.espacenet.com/patent/search?q={query}" target="_blank" style="
            display: block;
            background: #003399;
            color: white;
            padding: 12px 10px;
            text-align: center;
            text-decoration: none;
            border-radius: 8px;
            font-weight: bold;
        ">🇪🇺 Espacenet</a>
        """, unsafe_allow_html=True)
    with col3:
        st.markdown(f"""
        <a href="https://patentscope.wipo.int/search/en/search.jsf?query={query}" target="_blank" style="
            display: block;
            background: #00A0D2;
            color: white;
            padding: 12px 10px;
            text-align: center;
            text-decoration: none;
            border-radius: 8px;
            font-weight: bold;
        ">🌐 WIPO</a>
        """, unsafe_allow_html=True)
    with col4:
        st.markdown("""
        <a href="https://ppubs.uspto.gov/pubwebapp/static/pages/searchable/home.html" target="_blank" style="
            display: block;
            background: #002868;
            color: white;
            padding: 12px 10px;
            text-align: center;
            text-decoration: none;
            border-radius: 8px;
            font-weight: bold;
        ">🇺🇸 USPTO</a>
        """, unsafe_allow_html=True)
    
    # Row 3: Research Databases
    st.markdown("#### 📚 Research & Academic")
    col1, col2, col3 = st.columns(3)
    with col1:
        st.markdown(f"""
        <a href="https://scholar.google.com/scholar?q={query}" target="_blank" style="
            display: block;
            background: #4285F4;
            color: white;
            padding: 12px 10px;
            text-align: center;
            text-decoration: none;
            border-radius: 8px;
            font-weight: bold;
        ">📖 Google Scholar</a>
        """, unsafe_allow_html=True)
    with col2:
        st.markdown("""
        <a href="https://www.lens.org/lens/search/patent/structured" target="_blank" style="
            display: block;
            background: #6B4C9A;
            color: white;
            padding: 12px 10px;
            text-align: center;
            text-decoration: none;
            border-radius: 8px;
            font-weight: bold;
        ">🔬 Lens.org</a>
        """, unsafe_allow_html=True)
    with col3:
        st.markdown("""
        <a href="https://www.freepatentsonline.com/" target="_blank" style="
            display: block;
            background: #2E7D32;
            color: white;
            padding: 12px 10px;
            text-align: center;
            text-decoration: none;
            border-radius: 8px;
            font-weight: bold;
        ">📋 Free Patents</a>
        """, unsafe_allow_html=True)
    
    # Search Tips
    with st.expander("💡 How to Search Effectively", expanded=False):
        st.markdown("""
        **For IPO (Indian Patent Office):**
        1. Go to InPASS and select "Patent" search
        2. Enter IPC codes from above (e.g., G06F, H04L)
        3. Add keywords from your invention
        4. Check both granted patents AND applications
        
        **For Global Databases:**
        1. Use the same IPC codes for consistency
        2. Try different keyword combinations
        3. Check patents from the last 20 years
        4. Look for both utility patents and applications
        
        **Keywords to try:**
        """ + ", ".join(search_terms[:8] if search_terms else ["your", "keywords", "here"]))

st.markdown("---")

def draft_detailed_description(abstract, drawing_summary):
    return generate_detailed_description(
        abstract=abstract,
        claims=st.session_state.claims,
        drawing_summary=drawing_summary,
        field_of_invention=st.session_state.field_of_invention,
        background=st.session_state.background,
        objects=st.session_state.objects_of_invention,
        component_registry=st.session_state.get("component_registry"),
    )


def draft_brief_description(abstract, drawing_summary):
    if st.session_state.diagrams and not drawing_summary.strip():
        return get_figure_descriptions(st.session_state.diagrams)
    return generate_brief_description(abstract, figure_descriptions=drawing_summary)


# ------------------- BATCH GENERATION -------------------
st.markdown("## 🚀 Generate a Patent Draft")

col_gen1, col_gen2 = st.columns(2)

with col_gen1:
    if st.button("⚡ Generate ALL Patent Sections", type="primary", use_container_width=True):
        if not abstract:
            st.warning("Please enter an abstract first.")
        else:
            progress_bar = st.progress(0, text="Creating component registry...")
            try:
                registry = create_unified_registry(abstract, drawing_summary)
            except Exception as e:
                st.warning(f"Component extraction failed: {e}. Using the fallback registry.")
                registry = ComponentRegistry()
                registry._create_fallback_components(abstract)
            st.session_state.component_registry = registry.to_dict()

            sections = [
                ("Title", "title", lambda: generate_title_from_abstract(abstract)),
                ("Claims", "claims", lambda: generate_claims_from_abstract(
                    abstract, component_registry=st.session_state.component_registry
                )),
                ("Summary", "summary", lambda: summarize_abstract(abstract)),
                ("Field of the Invention", "field_of_invention", lambda: generate_field_of_invention(abstract)),
                ("Background", "background", lambda: generate_background_locally(abstract)),
                ("Objects", "objects_of_invention", lambda: generate_objects_of_invention(abstract)),
                ("Brief Description of the Drawings", "brief_description", lambda: draft_brief_description(abstract, drawing_summary)),
                ("Industrial Applicability", "industrial_applicability", lambda: generate_industrial_applicability(
                    abstract, field_of_invention=st.session_state.field_of_invention
                )),
                ("Detailed Description", "detailed_description", lambda: draft_detailed_description(abstract, drawing_summary)),
            ]

            review = []
            failed = []
            for index, (name, key, generate) in enumerate(sections):
                progress_bar.progress(index / len(sections), text=f"Generating {name}...")
                try:
                    if key == "detailed_description" and "Claims" in failed:
                        raise ValueError("Generate claims first.")
                    result = generate()
                    value = result.get("title" if key == "title" else "text", "") if isinstance(result, dict) else result
                    if not isinstance(value, str) or not value.strip():
                        raise ValueError("The generator returned no text.")
                    st.session_state[key] = value
                    if isinstance(result, dict) and result.get("valid") is False:
                        review.append(name)
                except Exception as e:
                    failed.append(name)
                    st.warning(f"{name} generation failed: {e}")

            progress_bar.progress(1.0, text="Draft generation finished.")
            if failed:
                st.warning(f"Generated {len(sections) - len(failed)} of {len(sections)} sections. Retry the failed sections below.")
            else:
                st.success("All nine draft sections generated. Scroll down to review.")
            if review:
                st.warning(f"Generator checks flagged these sections for review: {', '.join(review)}")

with col_gen2:
    st.info("""
    **Batch generation drafts:**
    - Title (≤15 words)
    - Claims (IPO format)
    - Summary
    - Field of Invention
    - Background
    - Objects
    - Brief Description of Drawings
    - Detailed Description (with embodiments)
    - Industrial Applicability
    """)

st.markdown("---")

# ------------------- INDIVIDUAL SECTIONS -----------------
if st.button("📌 Generate Title", disabled=not abstract):
    with st.spinner("Generating title..."):
        try:
            result = generate_title_from_abstract(abstract)
            if isinstance(result, dict):
                st.session_state.title = result.get("title", "")
            else:
                st.session_state.title = result
            st.success("Done!")
        except Exception as e:
            st.error(f"❌ Title generation failed: {e}")

if st.session_state.title:
    title_text = st.session_state.title
    title_word_count = PatentValidator.count_words(title_text)
    
    with st.expander("📘 Title"):
        st.write(title_text)
        
        # Title Word Count Validation
        if title_word_count > 15:
            st.error(f"❌ Title: {title_word_count}/15 words - **Too long!** Reduce by {title_word_count - 15} words.")
        elif title_word_count < 5:
            st.warning(f"⚠️ Title: {title_word_count}/15 words - Consider making it more descriptive")
        else:
            st.success(f"✅ Title: {title_word_count}/15 words - IPO compliant")


if st.button("🔖 Generate Claims", disabled=not abstract):
    with st.spinner("Generating claims..."):
        try:
            # Use unified registry for consistent reference numerals
            result = generate_claims_from_abstract(
                abstract,
                component_registry=st.session_state.get("component_registry")
            )
            if isinstance(result, dict):
                st.session_state.claims = result.get("text", result.get("claims", ""))
            else:
                st.session_state.claims = result
            st.success("Done!")
        except Exception as e:
            st.error(f"Claim generation failed: {e}")

if st.session_state.claims:
    with st.expander("🧾 Claims"):
        st.write(st.session_state.claims)


if st.button("🧷 Generate Summary", disabled=not abstract):
    with st.spinner("Generating summary..."):
        try:
            result = summarize_abstract(abstract)
            if isinstance(result, dict):
                st.session_state.summary = result.get("text", result.get("summary", ""))
            else:
                st.session_state.summary = result
            st.success("✅ Summary generated!")
        except Exception as e:
            st.error(f"❌ Summary generation failed: {e}")

if st.session_state.summary:
    with st.expander("📄 Summary"):
        st.write(st.session_state.summary)


if st.button("📚 Field of the Invention", disabled=not abstract):
    with st.spinner("Generating field of the invention..."):
        try:
            result = generate_field_of_invention(abstract)
            if isinstance(result, dict):
                st.session_state.field_of_invention = result.get("text", result.get("field", ""))
            else:
                st.session_state.field_of_invention = result
            st.success("Done!")
        except Exception as e:
            st.error(f"❌ Field generation failed: {e}")

if st.session_state.field_of_invention:
    with st.expander("📘 Field of the Invention"):
        st.write(st.session_state.field_of_invention)


if st.button("🧠 Background", disabled=not abstract):
    with st.spinner("Generating background..."):
        try:
            result = generate_background_locally(abstract)
            if isinstance(result, dict):
                st.session_state.background = result.get("text", result.get("background", ""))
            else:
                st.session_state.background = result
            st.success("Done!")
        except Exception as e:
            st.error(f"❌ Background generation failed: {e}")

if st.session_state.background:
    with st.expander("🔍 Background"):
        st.write(st.session_state.background)


if st.button("🎯 Objects of the Invention", disabled=not abstract):
    with st.spinner("Generating objects of the invention..."):
        try:
            result = generate_objects_of_invention(abstract)
            if isinstance(result, dict):
                text = result.get("text", result.get("objects", ""))
            else:
                text = result
            
            # Clean markdown headers and formatting
            text = re.sub(r'^#+\s+', '', text, flags=re.MULTILINE)  # Remove markdown headers
            text = re.sub(r'\*\*([^*]+)\*\*', r'\1', text)  # Remove bold
            text = re.sub(r'__([^_]+)__', r'\1', text)  # Remove underline
            
            st.session_state.objects_of_invention = text
            st.success("Done!")
        except Exception as e:
            st.error(f"❌ Objects generation failed: {e}")

if st.session_state.objects_of_invention:
    with st.expander("🎯 Objects of the Invention"):
        st.text(st.session_state.objects_of_invention)  # Use st.text instead of st.write


if st.button("📝 Detailed Description"):
    if not st.session_state.claims:
        st.warning("Please generate claims first.")
    else:
        with st.spinner("Generating detailed description..."):
            try:
                result = draft_detailed_description(abstract, drawing_summary)
                text = result.get("text", "") if isinstance(result, dict) else result
                if not text or not text.strip():
                    raise ValueError("The generator returned no text.")
                st.session_state.detailed_description = text
                if isinstance(result, dict) and result.get("valid") is False:
                    st.warning("Generator checks flagged the detailed description for review.")
                else:
                    st.success("Detailed description generated.")
            except Exception as e:
                st.error(f"Detailed description generation failed: {e}")

if st.session_state.get("detailed_description") and len(st.session_state.get("detailed_description", "")) > 50:
    with st.expander("📘 Detailed Description", expanded=True):
        st.markdown(st.session_state.detailed_description)

if st.button("📊 Brief Description of Drawings"):
    if not abstract:
        st.warning("Please enter the abstract.")
    else:
        with st.spinner("Generating brief description of drawings..."):
            try:
                result = draft_brief_description(abstract, drawing_summary)
                text = result.get("text", "") if isinstance(result, dict) else result
                if not text or not text.strip():
                    raise ValueError("The generator returned no text.")
                st.session_state.brief_description = text
                st.success("Brief description of the drawings generated.")
            except Exception as e:
                st.error(f"❌ Brief description generation failed: {e}")

if st.session_state.get("brief_description"):
    with st.expander("🖼️ Brief Description of the Drawings"):
        st.write(st.session_state.brief_description)


if st.button("🏭 Industrial Applicability"):
    if not abstract:
        st.warning("Please enter the abstract.")
    else:
        with st.spinner("Generating industrial applicability..."):
            try:
                result = generate_industrial_applicability(
                    abstract=abstract,
                    field_of_invention=st.session_state.field_of_invention
                )

                if isinstance(result, dict):
                    st.session_state.industrial_applicability = result.get("text", "")
                else:
                    st.session_state.industrial_applicability = result or "⚠️ No output generated."

                st.success("Done!")
            except Exception as e:
                st.error(f"❌ Industrial applicability generation failed: {e}")

if st.session_state.get("industrial_applicability"):
    with st.expander("🏭 Industrial Applicability"):
        st.write(st.session_state.industrial_applicability)

if st.button("🖼️ Summary of Drawings"):
    if not abstract:
        st.warning("Please enter the invention abstract.")
    else:
        with st.spinner("Generating summary of drawings..."):
            try:
                result = generate_drawing(abstract)
                if isinstance(result, dict):
                    st.session_state.summary_drawings = result.get("text", "")
                else:
                    st.session_state.summary_drawings = result or "⚠️ No output generated."
                st.success("Done!")
            except Exception as e:
                st.error(f"❌ Drawing summary failed: {e}")

if st.session_state.get("summary_drawings"):
    with st.expander("📷 Summary of Drawings"):
        st.write(st.session_state.summary_drawings)


# ------------------ PATENT DIAGRAMS (Auto-Generate) ----------------------
st.markdown("## 📊 Patent Diagrams (IPO Figures)")

# Detect if user provided physical view descriptions
physical_view_keywords = ['perspective', 'exploded', 'cross-section', 'isometric', 'elevation', 
                          'front view', 'side view', 'top view', 'bottom view', 'rear view',
                          'sectional', 'assembly', 'detail view']
has_physical_views = any(kw in drawing_summary.lower() for kw in physical_view_keywords) if drawing_summary else False

if has_physical_views:
    st.warning("""
    ⚠️ **Physical Drawing Views Detected**
    
    Your drawing summary describes physical views (perspective, exploded, cross-section, etc.) which require **manual CAD/illustration tools** to create accurately.
    
    The auto-generated diagrams below are **schematic diagrams** (block diagram, flowchart, sequence) suitable for:
    - System architecture documentation
    - Method/process visualization
    - Component interaction flows
    
    For physical engineering views, please use:
    - **CAD software** (AutoCAD, SolidWorks, Fusion 360)
    - **Illustration tools** (Adobe Illustrator, Inkscape)
    - **AI image generators** (see Image Generation section below)
    
    The **Brief Description of Drawings** section will correctly use YOUR descriptions for physical views.
    """)
else:
    st.info("🎨 Auto-generate patent diagrams: Block Diagram (Fig 1), Flowchart (Fig 2), Sequence Diagram (Fig 3)")

if has_physical_views:
    st.info("""
    The PDF can include placeholders when the Brief Description of the Drawings lists numbered figures.
    """)
    
    # Don't show diagram generation button for physical views
    if st.button("📊 Generate Schematic Diagrams Anyway (for reference only)"):
        if abstract:
            with st.spinner("Generating reference diagrams..."):
                try:
                    diagrams = generate_all_diagrams(
                        abstract, drawing_summary, first_claim(st.session_state.claims),
                        physical_output_dir=new_drawing_directory(),
                    )
                    st.session_state.diagrams = diagrams
                    st.warning("⚠️ These are SCHEMATIC diagrams, not the physical views you described. Use for reference only.")
                    # Show any additional warnings from parsing
                    for warn in diagrams.get("drawing_warnings", []):
                        st.warning(warn)
                except Exception as e:
                    st.error(f"❌ Diagram generation failed: {e}")
else:
    if st.button("📊 Generate Patent Diagrams"):
        if not abstract:
            st.warning("Please enter the invention abstract.")
        else:
            with st.spinner("Generating IPO-compliant diagrams using AI..."):
                try:
                    diagrams = generate_all_diagrams(
                        abstract, drawing_summary, first_claim(st.session_state.claims),
                        physical_output_dir=new_drawing_directory(),
                    )
                    st.session_state.diagrams = diagrams
                    
                    # SYNC: Copy physical drawings to display section if generated
                    if diagrams.get("has_physical_drawings") and diagrams.get("physical_drawings"):
                        st.session_state.physical_drawings = {
                            "drawings": diagrams["physical_drawings"],
                            "brief_description": diagrams.get("physical_brief_description", ""),
                            "reference_numerals": diagrams.get("components", {}).get("reference_numerals", {}),
                            "warnings": ["Auto-generated from diagram pipeline"],
                            "success": True
                        }
                        st.success(f"✅ Diagrams + Physical drawings generated! (Type: {diagrams.get('invention_type', 'unknown')})")
                    elif diagrams.get("claim_1_synced"):
                        st.success("Diagrams generated with Claim 1 as a reference.")
                    else:
                        st.success("✅ Diagrams generated. Generate Claims first for best consistency.")
                    
                    for warn in diagrams.get("drawing_warnings", []):
                        st.info(warn)
                except Exception as e:
                    st.error(f"❌ Diagram generation failed: {e}")

# ============== AI PHYSICAL DRAWING GENERATION ================
st.markdown('<div class="section-header">🏗️ AI Physical Drawings (CAD-Style)</div>', unsafe_allow_html=True)
st.info("""
**NEW! Generate AI-powered physical drawings:**
- **Isometric View** (FIG. 1) - 3D external view
- **Exploded View** (FIG. 2) - Assembly components  
- **Cross-Section View** (FIG. 3) - Internal structure
- **Detail View** (FIG. 4) - Component close-up

⚠️ These are AI-generated conceptual drawings. May need refinement for final IPO submission.
""")

if st.button("🏗️ Generate AI Physical Drawings"):
    if not abstract:
        st.warning("Please enter the invention abstract.")
    else:
        with st.spinner("Generating AI-powered physical drawings..."):
            try:
                result = generate_patent_drawings(
                    abstract, first_claim(st.session_state.claims),
                    output_dir=new_drawing_directory(),
                )
                if result.get("success"):
                    st.session_state.physical_drawings = result
                    st.success("Conceptual physical drawings generated.")
                    for warning in result.get("warnings", []):
                        st.warning(warning)
                else:
                    st.error(result.get("error") or "Physical drawing generation failed.")

            except Exception as e:
                st.error(f"❌ Physical drawing generation failed: {e}")

# Display generated physical drawings
if st.session_state.get("physical_drawings"):
    result = st.session_state.physical_drawings
    
    st.markdown("### 📐 Generated Drawing Placeholders")
    
    # Show reference numerals
    st.markdown("**Reference Numerals:**")
    ref_nums = result.get("reference_numerals", {})
    ref_text = " | ".join([f"({v}) {k[:30]}" for k, v in sorted(ref_nums.items(), key=lambda x: x[1])[:8]])
    st.code(ref_text)
    
    # Show each drawing
    drawings = result.get("drawings", {})
    for dtype, drawing in drawings.items():
        with st.expander(f"📄 Figure {drawing.figure_number}: {dtype.upper().replace('_', ' ')} VIEW"):
            st.markdown(f"**Description:** {drawing.description}")
            
            if drawing.image_path and os.path.exists(drawing.image_path):
                if drawing.image_path.endswith('.png'):
                    st.image(drawing.image_path, caption=f"Figure {drawing.figure_number}")
                else:
                    with open(drawing.image_path, 'r') as f:
                        st.text(f.read())
            
            st.markdown("**Components to show:**")
            for comp in drawing.components[:6]:
                ref = drawing.reference_numerals.get(comp, "?")
                st.markdown(f"- ({ref}) {comp}")
            
            if drawing.warnings:
                for w in drawing.warnings:
                    st.warning(w)
    
    # Show brief description
    st.markdown("### 📝 Brief Description of Drawings")
    st.text_area("Copy this for your patent document:", result.get("brief_description", ""), height=200)


if st.session_state.get("diagrams"):
    diagrams = st.session_state.diagrams
    
    # View mode toggle
    view_mode = st.radio(
        "📺 View Mode:",
        ["Preview (Colored)", "📋 IPO Formal (for Patent Filing)"],
        horizontal=True,
        help="Preview mode shows colored diagrams. IPO Formal mode shows black/white diagrams with reference numerals suitable for Indian Patent Office filing."
    )
    
    if view_mode == "Preview (Colored)":
        # Preview diagrams (colored Mermaid - for quick visualization)
        st.markdown("### 🎨 Preview Diagrams (Colored)")
        
        # Figure 1 - Block Diagram
        with st.expander("📊 Figure 1: Block Diagram (System Architecture)", expanded=True):
            st.markdown("**Block diagram showing main components and connections**")
            st.markdown(diagrams.get("fig1_block", ""))
        
        # Figure 2 - Flowchart
        with st.expander("📈 Figure 2: Flowchart (Method/Process)", expanded=True):
            st.markdown("**Flowchart depicting the method steps**")
            st.markdown(diagrams.get("fig2_flowchart", ""))
        
        # Figure 3 - Sequence Diagram  
        with st.expander("🔄 Figure 3: Sequence Diagram (Interactions)", expanded=True):
            st.markdown("**Sequence diagram showing component interactions**")
            st.markdown(diagrams.get("fig3_sequence", ""))
    
    else:
        # IPO Formal diagrams (black/white with reference numerals)
        st.markdown("### 📋 IPO-Compliant Patent Figures")
        st.success("✅ These diagrams follow Indian Patent Office drawing specifications:")
        st.markdown("""
        - ✓ **Black & White only** (no colors)
        - ✓ **Reference numerals** (100, 110, 120...)
        - ✓ **Step numbering** (S101, S102...) for flowcharts
        - ✓ **Standard patent format** with figure captions
        """)
        
        # Figure 1 - Block Diagram (IPO)
        with st.expander("📊 Figure 1: Block Diagram (IPO Format)", expanded=True):
            st.markdown(diagrams.get("fig1_block_ipo", ""))
        
        # Figure 2 - Flowchart (IPO)
        with st.expander("📈 Figure 2: Flowchart (IPO Format)", expanded=True):
            st.markdown(diagrams.get("fig2_flowchart_ipo", ""))
        
        # Figure 3 - Sequence Diagram (IPO)
        with st.expander("🔄 Figure 3: Sequence Diagram (IPO Format)", expanded=True):
            st.markdown(diagrams.get("fig3_sequence_ipo", ""))
        
        # Reference Numerals Table
        with st.expander("📋 Reference Numerals Table", expanded=True):
            st.code(diagrams.get("reference_numerals", "No reference numerals generated."))
    
    # Brief Description of Drawings (for patent specification)
    st.markdown("---")
    with st.expander("📝 Brief Description of Drawings (IPO Format)", expanded=False):
        fig_desc = get_figure_descriptions(diagrams)
        st.text(fig_desc)
        
        col1, col2 = st.columns(2)
        with col1:
            st.download_button(
                label="📥 Download Brief Description",
                data=fig_desc,
                file_name="brief_description_of_drawings.txt",
                mime="text/plain"
            )
        with col2:
            # Download all diagrams as a combined text file
            all_diagrams_text = f"""PATENT DRAWINGS - IPO COMPLIANT
================================

{diagrams.get("fig1_block_ipo", "")}

---

{diagrams.get("fig2_flowchart_ipo", "")}

---

{diagrams.get("fig3_sequence_ipo", "")}

---

{fig_desc}
"""
            st.download_button(
                label="📥 Download All Diagrams",
                data=all_diagrams_text,
                file_name="patent_diagrams_ipo.txt",
                mime="text/plain"
            )

# ------------------ PATENT IMAGE GENERATION ----------------------
st.markdown("## 🖼️ Drawing Prompts and PNG Figures")

col_img1, col_img2 = st.columns(2)

with col_img1:
    if st.button("🖼️ Generate Image Prompts"):
        if not abstract:
            st.warning("Please enter the invention abstract first.")
        else:
            with st.spinner("Analyzing invention components..."):
                try:
                    components = extract_components_for_images(abstract)
                    st.session_state.image_prompts = PatentImageGenerator().get_image_prompts_for_api(abstract, components)
                except Exception as e:
                    st.error(f"Image prompt generation failed: {e}")

with col_img2:
    if st.button("📐 Generate PNG Diagrams"):
        if not abstract:
            st.warning("Please enter the invention abstract first.")
        else:
            with st.spinner("Generating black-and-white schematic figures..."):
                try:
                    from programmatic_diagram_generator import generate_patent_diagrams

                    diagram_paths = generate_patent_diagrams(abstract, output_dir=new_drawing_directory())
                    if not diagram_paths:
                        raise ValueError("The generator returned no images.")
                    st.session_state.programmatic_diagrams = diagram_paths
                    st.success("PNG diagrams generated.")
                except Exception as e:
                    st.error(f"PNG diagram generation failed: {e}")

if st.session_state.image_prompts:
    with st.expander("Image prompts", expanded=True):
        for figure in st.session_state.image_prompts:
            st.markdown(figure["title"])
            st.code(figure["prompt"], language=None)

if st.session_state.get("programmatic_diagrams"):
    st.markdown("### 📊 Generated Patent Diagrams")
    
    for fig_name, fig_path in st.session_state.programmatic_diagrams.items():
        with st.expander(f"📐 {fig_name.replace('_', ' ').title()}", expanded=True):
            try:
                st.image(fig_path, caption=fig_name.replace('_', ' ').title())
                with open(fig_path, "rb") as f:
                    st.download_button(
                        f"📥 Download {fig_name}.png",
                        f.read(),
                        file_name=f"{fig_name}.png",
                        mime="image/png",
                        key=f"dl_{fig_name}"
                    )
            except Exception as e:
                st.error(f"Could not display: {e}")


st.markdown("## 📚 IPC Classifier (Indian Patents)")
if st.button("🏷️ Classify IPC"):
    with st.spinner("Classifying IPC..."):
        try:
            result = classify_ipc(abstract)
            st.session_state.ipc_result = result or "⚠️ No result."
            st.success("Done!")
        except Exception as e:
            st.session_state.ipc_result = f"❌ Exception: {e}"
            st.error(f"❌ IPC classification failed: {e}")

if st.session_state.get("ipc_result"):
    with st.expander("🔍 IPC Classification"):
        st.code(st.session_state.ipc_result)

if abstract:
    st.markdown("---")
    with st.expander("✏️ Edit Draft Sections"):
        selected_section = st.selectbox(
            "Section to edit", list(SPECIFICATION_SECTIONS),
            format_func=SPECIFICATION_SECTIONS.__getitem__,
            key="section_editor_selection",
        )
        editor_baseline = (selected_section, st.session_state[selected_section])
        if st.session_state.get("editor_baseline") != editor_baseline:
            st.session_state.section_editor_text = editor_baseline[1]
            st.session_state.editor_baseline = editor_baseline

        st.caption("Save each section before switching to another.")
        with st.form("section_editor"):
            st.text_area("Section text", key="section_editor_text", height=280)
            st.form_submit_button("Save Section", on_click=save_draft_section, args=(selected_section,))

st.markdown("---")
st.markdown("## 🔍 Patent Quality Verification")
st.caption("Five AI agents review the title, abstract, claims, background, and summary.")

sections_to_verify = {
    "title": st.session_state.title,
    "abstract": abstract,
    "claims": st.session_state.claims,
    "background": st.session_state.background,
    "summary": st.session_state.summary,
}
if st.button("✅ Run 5-Agent Verification"):
    missing = [key for key, value in sections_to_verify.items() if not value]
    if missing:
        st.warning(f"Generate or enter these sections first: {', '.join(missing)}")
    else:
        with st.spinner("Running CrewAI verification via OpenRouter..."):
            try:
                from patent_verifier import verify_patent_5_sections

                report = verify_patent_5_sections(sections_to_verify)
                st.session_state.verification_report = (sections_to_verify, report)
            except Exception as e:
                st.error(f"Verification failed: {e}")
                st.info("Check OPENROUTER_API_KEY and access to the verification model.")

verified_sections, report = st.session_state.get("verification_report", ({}, ""))
if verified_sections == sections_to_verify:
    with st.expander("📊 Verification Report", expanded=True):
        st.text(report)

st.markdown("---")
st.markdown("## 📄 Export Patent Document")

# ===================== SECTION COMPLETENESS CHECKLIST =====================
st.markdown("### ✅ Section Completeness Checklist")
st.caption("Review these checks before using the draft. You can download a draft at any stage.")

# Gather all sections for validation
validation_sections = {
    **{key: st.session_state[key] for key in SPECIFICATION_SECTIONS},
    "abstract": abstract,
}

# Get checklist
checklist = get_section_checklist(validation_sections)
completed_count, total_count = PatentValidator.get_completeness_score(validation_sections)
completion_percent = int((completed_count / total_count) * 100) if total_count > 0 else 0

# Display progress bar
st.progress(completion_percent / 100, text=f"Completion: {completed_count}/{total_count} sections ({completion_percent}%)")

# Display checklist
with st.expander("📋 View Section Status", expanded=False):
    for section_name, is_complete, word_info in checklist:
        if is_complete:
            st.markdown(f"✅ **{section_name}** - {word_info}")
        else:
            st.markdown(f"❌ **{section_name}** - {word_info}")

# Check if ready for export
can_export, issues = PatentValidator.can_export(validation_sections)

if not can_export:
    st.warning(f"The draft has {len(issues)} checklist issues.")
    for issue in issues:
        st.markdown(f"- {issue}")
else:
    st.success("The draft passed the basic section checklist.")
# ===================== END CHECKLIST =====================

diagram_paths = []
if not has_physical_views:
    diagram_paths = [
        path for path in st.session_state.get("programmatic_diagrams", {}).values()
        if os.path.isfile(path)
    ]

if any(validation_sections.get(key) for key in ("claims", "detailed_description", "brief_description")):
    review_issues = PatentValidator.review_consistency(validation_sections, len(diagram_paths))
    with st.expander("Draft Consistency Review", expanded=bool(review_issues)):
        st.caption("Local text checks for claim numbering, dependencies, reference numerals, and figure labels.")
        if review_issues:
            for issue in review_issues:
                st.warning(issue)
        else:
            st.write("No issues found by these checks in the current draft.")

pdf_sections = {
    "Title": st.session_state.title or "[Not Generated]",
    "Abstract": abstract or "[Not Provided]",
    **{label: st.session_state[key] for key, label in SPECIFICATION_SECTIONS.items() if key != "title"},
}

with st.expander("📋 Preview Export Sections"):
    for section_name, content in pdf_sections.items():
        if content and content not in ("[Not Generated]", "[Not Provided]"):
            st.write(f"✅ **{section_name}** · {PatentValidator.count_words(content)} words")
        else:
            st.write(f"❌ **{section_name}** · Missing")

if abstract:
    export_options = {
        "applicant_name": applicant_name,
        "inventor_name": inventor_name,
        "diagram_paths": diagram_paths,
    }

    export_inputs = (pdf_sections, export_options)
    previous_inputs, export_files = st.session_state.get("export_files", (None, {}))
    if previous_inputs != export_inputs:
        export_files = {}
        st.session_state.export_files = (export_inputs, export_files)

    formats = [
        ("PDF", create_patent_pdf, "patent_document_ipo.pdf", "application/pdf"),
        ("DOCX", create_patent_docx, "patent_application_ipo.docx",
         "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
    ]
    for column, (label, export, filename, mime) in zip(st.columns(2), formats):
        with column:
            if st.button(f"Generate {label}"):
                try:
                    with st.spinner(f"Preparing {label} draft..."), BytesIO() as output:
                        export(pdf_sections, output, **export_options)
                        export_files[label] = output.getvalue()
                except Exception as e:
                    st.error(f"{label} generation failed: {e}")
            if label in export_files:
                st.download_button(
                    f"Download Patent {label}", export_files[label], file_name=filename, mime=mime
                )
else:
    st.info("Enter an abstract to enable document export.")

# ------------------- IPO FORM TEMPLATES -------------------
st.markdown("---")
st.markdown("### 📋 IPO Form Templates")
st.caption("Generate plain-text draft templates for Forms 1, 3, and 5.")

form_inputs = {
    "title": st.session_state.title,
    "applicant_name": applicant_name.strip(),
    "applicant_address": applicant_address.strip(),
    "applicant_nationality": applicant_nationality,
    "inventor_name": inventor_name.strip(),
    "inventor_address": inventor_address.strip(),
    "inventor_nationality": inventor_nationality,
    "applicant_category": applicant_category,
}
required_form_fields = ("title", "applicant_name", "applicant_address", "inventor_name", "inventor_address")
if all(form_inputs[field] for field in required_form_fields):
    if st.button("Generate IPO Form Templates"):
        try:
            from ipo_forms_generator import generate_ipo_forms

            st.session_state.filing_forms = (form_inputs, generate_ipo_forms(**form_inputs))
        except Exception as e:
            st.error(f"Form generation failed: {e}")

    previous_inputs, forms = st.session_state.get("filing_forms", (None, {}))
    if previous_inputs == form_inputs:
        form_labels = [
            ("form_1", "Form 1", "Application for Grant of Patent", "IPO_Form_1_Application.txt"),
            ("form_3", "Form 3", "Statement and Undertaking", "IPO_Form_3_Statement.txt"),
            ("form_5", "Form 5", "Declaration of Inventorship", "IPO_Form_5_Declaration.txt"),
        ]
        for key, label, description, filename in form_labels:
            with st.expander(f"{label} – {description}", expanded=key == "form_1"):
                st.code(forms[key], language=None)
                st.download_button(f"Download {label}", forms[key], file_name=filename, mime="text/plain")
else:
    st.info("Enter the applicant and inventor names and addresses, and generate a title to enable form templates.")

st.markdown("---")

if st.button("🔄 Reset All"):
    clear_drawing_workspace()
    for key in list(st.session_state.keys()):
        del st.session_state[key]
    st.rerun()

