# IP Rater

A private, single-owner tool for rating the commercial readiness of uploaded PDF or DOCX documents and pasted text. It finds asset candidates using keyword rules, gives you a weighted rubric, and uses sales records or comparable asking prices to estimate an offer price. Uploading or pasting text drafts the assessment automatically. For dependable extraction, use labels such as Buyer, Buyer task, Usage rights, Currency, Test price, Expected sales, Variable cost per sale, Paid pilot, and Comparable price. Keep one field per line. Review inferred fields and the readiness scores before generating a brief. It imports no market data automatically.

## Local use

Run in Python 3.12:

```sh
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python app.py
```

Open http://127.0.0.1:8000 and click **Try an example** for sample text. Documents are processed in memory. Saved briefs stay in the current browser and may include a short document excerpt. Download important briefs for backup. PDF scans require OCR before upload, and older Word DOC files must first be saved as DOCX.

## GitHub and Render

1. Push this project to a GitHub repository on branch `main`.
2. In Render, create a Blueprint from that repository. Allow Render access to this specific repository.
3. Open the generated Render URL and test an example brief. The Blueprint configures deployment after passing GitHub checks. Render runs the app.
4. The Blueprint defaults to free hosting, which idles. Select paid compute in the Blueprint if you require continuous availability and have approved recurring costs.

The deployed app has no password protection. Anyone with its URL can use it, so do not submit sensitive documents.

Document analysis uses rules and manually supplied commercial evidence. Compare offers in the same currency and with similar deliverables, rights, and buyer context. Contribution scenarios exclude fixed costs.

## Suggested offer prices

Each asset receives a price per offer. The rater uses a stated test price first, then the median of stated paid prices or comparable asking prices. With no suitable figures, it chooses within a fixed currency and offer-type band using the document's draft scores for buyer pain, usability, differentiation, and repeatability. These bands are sales-test assumptions. They do not establish the market value of the IP rights.

For documents describing multiple assets, prefix monetary or sales fields with the asset type and a pipe, for example `Template | Test price: ₹999` or `Workflow | Paid pilot: ₹12,000 — invoice 42`. Unscoped figures are used only when one asset is detected.

The Blue Ocean catalogue index covers tools #1–#150. It stores matching fingerprints and tool numbers instead of the source catalogue text. The rater prioritizes distinctive title matches, then looks for overlap in title and purpose. Clear matches adjust the starting band by catalogue group. Unclear or tied matches use the general band. The catalogue is a reference for tool type and purpose, with no transaction prices in the inventory.

Expected sales and variable cost per sale use scoped values stated in the document, including zero. Missing values are filled independently using an offer-specific 30-day sales-test target and a cost allowance that is a share of the suggested offer price. These are editable planning assumptions. The cost allowance follows changes to the test price until the user edits the cost directly.
