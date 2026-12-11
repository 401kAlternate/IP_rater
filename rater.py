"""Evidence-based offer estimates and document extraction."""
from io import BytesIO
from statistics import median
from zipfile import ZipFile
import re

from autofill import offer_price, suggest

import fitz
from docx import Document

MAX_TEXT = 120_000
WEIGHTS = {"Buyer pain": 25, "Usability": 25, "Differentiation": 20,
           "Demand evidence": 20, "Repeatability": 10}
PATTERNS = {
    "Framework": r"framework|methodology|rubric|scoring model|decision matrix",
    "Calculator": r"calculator|formula|spreadsheet|backtest|simulat",
    "Workflow": r"workflow|procedure|process|step [0-9]|playbook",
    "Checklist": r"checklist|check list|check each|verify each",
    "Template": r"template|worksheet|brief|tracker|evidence log",
    "Script": r"script|talk track|message sequence",
    "Dataset": r"dataset|data set|data dictionary",
}
OFFERS = {
    "Framework": ("A facilitated diagnostic", "a scored assessment and a decision brief"),
    "Calculator": ("A paid pilot", "one worked calculation, its assumptions and a decision brief"),
    "Workflow": ("An implementation sprint", "one configured workflow and a handover guide"),
    "Checklist": ("A self-serve checklist", "an editable checklist and a completed example"),
    "Template": ("A self-serve template", "an editable template and a completed example"),
    "Script": ("A script pack", "editable scripts and annotated examples"),
    "Dataset": ("A scoped data license", "a sample, data dictionary and clear usage terms"),
    "Guide": ("A practical guide", "a short guide and one worked example"),
}


def extract(kind, data):
    warnings = []
    if kind == "pdf":
        with fitz.open(stream=data, filetype="pdf") as doc:
            if doc.needs_pass:
                raise ValueError("Unlock the PDF before uploading it.")
            if len(doc) > 150:
                raise ValueError("Upload a PDF with 150 pages or fewer.")
            sections = []
            blanks = []
            for index, page in enumerate(doc, 1):
                content = page.get_text(sort=True).strip()
                if content:
                    sections.append(f"[Page {index}]\n{content}")
                else:
                    blanks.append(str(index))
            if blanks:
                warnings.append("Pages with no extractable text: " + ", ".join(blanks) +
                                ". Run OCR if these pages are scans.")
    elif kind == "docx":
        with ZipFile(BytesIO(data)) as archive:
            if sum(item.file_size for item in archive.infolist()) > 35_000_000:
                raise ValueError("The expanded Word file is too large.")
        document = Document(BytesIO(data))
        sections = []
        for index, block in enumerate(document.iter_inner_content(), 1):
            if hasattr(block, "text"):
                content = block.text.strip()
            else:
                content = "\n".join(" | ".join(cell.text for cell in row.cells)
                                    for row in block.rows).strip()
            if content:
                sections.append(f"[Block {index}]\n{content}")
    else:
        raise ValueError("Use a PDF or DOCX file. Save older DOC files as DOCX first.")
    text = "\n\n".join(sections)
    if not text:
        raise ValueError("No extractable text was found. Run OCR or paste the text.")
    if len(text) > MAX_TEXT:
        warnings.append("The preview includes the first 120,000 characters.")
    return {"text": text[:MAX_TEXT], "warnings": warnings}


def discover(text):
    sections = re.split(r"(?=^\[(?:Page|Block) \d+\]$)", text, flags=re.M)
    passages = []
    for section in sections:
        section = section.strip()
        if not section:
            continue
        location, separator, body = section.partition("\n")
        if not re.fullmatch(r"\[(?:Page|Block) \d+\]", location):
            body, location = section, "Pasted text"
        for line in re.split(r"\n+|(?<=[.!?])\s+", body):
            if line.strip():
                passages.append((location.strip("[]"), line.strip()))
    found = []
    for name, pattern in PATTERNS.items():
        matches = [(loc, line) for loc, line in passages if re.search(pattern, line, re.I)]
        if matches:
            loc, line = max(matches, key=lambda item: (len(re.findall(pattern, item[1], re.I)),
                                                       min(len(item[1]), 300)))
            found.append((len(matches), name, loc, line))
    found.sort(key=lambda row: -row[0])
    if not found:
        loc, line = max(passages, key=lambda row: len(row[1]))
        found = [(0, "Guide", loc, line)]
    return [{"type": name, "location": loc, "excerpt": line[:360],
             "offer": OFFERS[name][0], "deliverable": OFFERS[name][1]}
            for _, name, loc, line in found[:5]]


def rate(data):
    text = str(data.get("text", "")).strip()
    if len(text) < 30 or len(text) > MAX_TEXT:
        raise ValueError("Enter between 30 and 120,000 characters of document text.")
    buyer = str(data.get("buyer", "")).strip()
    job = str(data.get("job", "")).strip()
    rights = data.get("rights")
    can_sell = rights in {"Original", "Licensed for this offer"}
    currency = data.get("currency", "INR")
    if currency not in {"INR", "USD", "GBP", "EUR"}:
        raise ValueError("Choose a supported currency.")
    assets = discover(text)
    asset = next((item for item in assets if item["type"] == data.get("asset")), assets[0])
    if data.get("asset") and data["asset"] != asset["type"]:
        raise ValueError("Find assets again after editing the document.")
    ratings = data.get("ratings", {})
    score = 0
    for name, weight in WEIGHTS.items():
        value = ratings.get(name)
        if type(value) is not int or not 0 <= value <= 5:
            raise ValueError("Set each readiness rating from 0 to 5.")
        score += value * weight / 5
    evidence = data.get("evidence", [])
    if not isinstance(evidence, list) or len(evidence) > 30:
        raise ValueError("Use up to 30 evidence entries.")
    usable = {"Comparable asking price": [], "Paid sale or pilot": []}
    for row in evidence:
        amount = row.get("amount")
        kind = row.get("kind")
        if kind not in usable or type(amount) not in (float, int) or not 0 < amount <= 1e9:
            raise ValueError("Enter a valid positive price for each evidence entry.")
        if not str(row.get("source", "")).strip():
            raise ValueError("Add a source or reference for each evidence entry.")
        usable[kind].append(amount)
    paid = usable["Paid sale or pilot"]
    comps = usable["Comparable asking price"]
    observed = paid or comps
    bounds = [min(observed), max(observed)] if len(observed) >= 2 else None
    anchor = median(observed) if observed else None
    test_price = data.get("testPrice")
    cost = data.get("cost")
    sales = data.get("sales")
    for value, label, limit in [(test_price, "Test price", 1e9), (cost, "Cost", 1e9),
                                (sales, "Sales", 1e6)]:
        if value is not None and (type(value) not in (float, int) or not 0 <= value <= limit):
            raise ValueError(f"Enter a valid nonnegative {label.lower()}.")
    if sales is not None and int(sales) != sales:
        raise ValueError("Sales must be a whole number.")
    draft = suggest(text, asset["type"], len(assets) == 1, asset["excerpt"])
    if currency == draft["currency"] and test_price == draft["pricing"]["amount"]:
        pricing = draft["pricing"]
    elif test_price:
        pricing = {"amount": test_price, "range": None, "basis": "User-entered test price"}
    else:
        pricing = offer_price(asset["type"], currency, ratings, evidence, benchmark=draft["benchmark"])
    price = pricing["amount"]
    defaults = draft["assumptions"]
    cost_share = defaults["cost_share"]
    reference_cost = draft["cost"] if cost_share is None else round(price * cost_share, 2)
    sales_basis = defaults["sales"] if sales == draft["sales"] else "User-entered quantity"
    cost_basis = (defaults["cost"] if currency == draft["currency"] and cost == reference_cost
                  else "User-entered cost")
    scenario = None
    if price is not None and sales is not None:
        scenario = {"unit_price": price, "sales": sales, "cost": cost, "sales_basis": sales_basis,
                    "cost_basis": cost_basis, "revenue": round(price * sales, 2),
                    "contribution": round((price - cost) * sales, 2) if cost is not None else None}
    if not can_sell:
        action = "Confirm that you have permission to use and commercialize the material before testing an offer."
    elif not buyer or not job:
        action = "Name a specific buyer and the task they would pay to complete."
    else:
        action = (f"Show {asset['deliverable']} to five people in {buyer}. "
                  f"Ask whether they would pay to {job}. Record paid commitments and delivery costs.")
    confidence = "Moderate" if len(paid) >= 2 else "Low" if observed else "Insufficient"
    return {"asset": asset, "score": round(score), "ratings": ratings, "rights": rights,
            "buyer": buyer, "job": job, "currency": currency, "bounds": bounds,
            "anchor": anchor, "confidence": confidence, "paid_count": len(paid),
            "comparable_count": len(comps), "test_price": price, "pricing": pricing, "benchmark": draft["benchmark"],
            "scenario": scenario, "action": action, "evidence": evidence}
