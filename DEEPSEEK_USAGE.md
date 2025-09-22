
# 📄 `DEEPSEEK_USAGE.md`

```markdown
# DeepSeek Usage Notes

## Prompts Used
1. **Summarization**
```json
[
  {"role": "system", "content": "You are a concise scientific editor."},
  {"role": "user", "content": "Summarize in 1 sentence (<=25 words):\n<TITLE or ABSTRACT>"}
]
```
Why: keeps responses short and easy to scan.

2. **Categorization**
```json
[
  {"role": "system", "content": "You extract structured labels. Reply ONLY with JSON."},
  {"role": "user", "content": "Return JSON with keys: topic, methods, domain, safety_flags..."}
]
```
Why: structured JSON is easier to parse back into pandas.

## Most Effective Enrichment Strategies

- Summaries were the most useful because they turn jargon-heavy titles into something readable.

- Categorization was also nice because it gave consistent labels (methods, domain) across both sources.

## Challenges and Solutions

- Issue: Sometimes DeepSeek returned plain text instead of JSON.
- Fix: Wrapped the call in a try/except block and defaulted to putting the raw string in "topic".

- Issue: Abstracts were missing from OpenAlex for some papers.
- Fix: Fallback to using just the title.

## Cost Estimate

The instructor’s key had $99 of credits and I barely dented it. My runs only used a few cents at most.

## Creative Applications Discovered

- Could easily extend to content moderation (filtering medical claims).

- Could generate tags for building a search index.

- Could even translate non-English publications (I didn’t do this here, but it would be a one-line prompt change).