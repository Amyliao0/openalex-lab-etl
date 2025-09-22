
# 📄 `AI_USAGE.md`

```markdown
# AI Usage Notes

## Prompts to AI Tools
I used ChatGPT/DeepSeek to help generate:
- Boilerplate Python functions (ETL skeleton, retry logic, env loading).
- Prompt templates for summarization and categorization.
- Draft versions of this documentation.

---

## Code Provenance
- **Human-written by me**: 
  - Scraper function for the Autolab publications page (`scrape_autolab_publications`).
  - Adjustments to handle NoneType errors from OpenAlex API.
  - Decisions about which fields to keep/drop (`raw`, `safety_flags`).
- **AI-generated or assisted**: 
  - Initial layout of `main.py` and `deepseek_enrichment.py`.
  - Example retry/backoff logic.
  - PEP-8 style cleanup suggestions.

---

## Bugs Found and Fixes
- Bug: `NoneType` error when `primary_location.source` was null in OpenAlex JSON.  
  Fix: changed `.get("source", {})` to `(pl.get("source") or {})`.  
- Bug: DeepSeek sometimes returned invalid JSON.  
  Fix: try/except + default wrappers.

---

## Performance Comparisons
Not deeply tested, but enrichment API calls are the bottleneck. Fetching 200 papers took seconds, enrichment of 50 rows took ~3 minutes. Pandas cleaning was basically instant.
