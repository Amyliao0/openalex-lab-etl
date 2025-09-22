# Week 3: Data Alchemy – OpenAlex + Stanford NLP Pubs

## Project Description
This project builds an AI-enhanced ETL pipeline that combines:
1. **OpenAlex API** – fetching recent works about *large language model*.
2. **Autolab Publications page** – scraping publication titles from HTML.
3. **DeepSeek API** – enriching the combined dataset with intelligent summaries, topics, and method tags.

The purpose is to show how raw data from an API and a scraped website can be cleaned, merged, and then *made smarter* with AI enrichment.

---

## Data Sources
- **OpenAlex**: free scholarly metadata API. I searched for works with the query `"vision language model distillation"`.  
- **AutoLab Publications**: static HTML page (`https://autolab.berkeley.edu/publications.shtml`) listing papers. I scraped titles and links.  
- **DeepSeek API**: LLM used for summarization and categorization.

---

## DeepSeek Enhancements
For each record (OpenAlex or lab), DeepSeek was used to:
- **Summarize** the title/abstract into a one-sentence plain-English description.  
- **Categorize** into fields: `topic`, `methods`, and `domain`.  
This makes the dataset easier to browse and analyze, instead of dealing with raw long titles or missing context.

---

## Before/After Examples
**Before (raw from OpenAlex):**
```json
{
  "title": "VLAdaptor: Domain Adaptive Object Detection with Vision-Language Model Distillation",
  "abstract": null
}
```
**After (with DeepSeek):**
```json
{
  "title": "VLAdaptor: Domain Adaptive Object Detection with Vision-Language Model Distillation",
  "summary": "VLAdaptor enhances object detection across domains by distilling knowledge from vision–language models.",
  "topic": "VLM distillation",
  "methods": "domain adaptation, object detection",
  "domain": "computer vision"
}
```

## Installation

```bash
git clone <this-repo-url>
cd openalex-lab-etl
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```
### Set up .env (do not commit this file):

```ini
DEEPSEEK_API_KEY=sk-************
DEEPSEEK_BASE_URL=https://api.deepseek.com
```
## Usage
```bash
python main.py \
  --topic "large language model" \
  --lab_url "https://autolab.berkeley.edu/publications.shtml" \
```


### Outputs:

- Raw JSON/HTML in `data/raw/`

- Cleaned pre-AI dataset in `data/enriched/cleaned_pre_ai.csv`

- Final enriched dataset in `data/enriched/enriched.csv` and `.json`