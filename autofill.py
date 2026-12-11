"""Extract draft offer inputs from the document without external lookups."""
import re

CURRENCY = r"(?:(?<![A-Za-z])(?:INR|USD|GBP|EUR)(?![A-Za-z])|₹|\$|£|€)"
AMOUNT = r"(?:\d[\d,]*(?:\.\d{1,2})?)"
CODES = {"₹": "INR", "$": "USD", "£": "GBP", "€": "EUR"}


def field(text, names):
    match = re.search(r"(?im)^\s*(?:" + names + r")\s*[:=–—-]\s*([^\n]+)", text)
    return match[1].strip()[:240] if match else ""


def money(text):
    match = re.search(r"(?:(?P<prefix>" + CURRENCY + r")\s*)?"
                      r"(?P<amount>" + AMOUNT + r")"
                      r"(?:\s*(?P<suffix>" + CURRENCY + r"))?", text, re.I)
    if not match:
        return None, None
    unit = (match["prefix"] or match["suffix"] or "").upper()
    return float(match["amount"].replace(",", "")), CODES.get(unit, unit) or None


def suggest(text, asset):
    buyer = field(text, r"target buyers?|buyers?|target audience|audience|ideal customer|customer segment|who it.s for")
    job = field(text, r"job to be done|buyer.s task|task they.d pay to complete|buyer task|use case|purpose")
    if not buyer:
        match = re.search(r"\b(?:designed|built|intended|made) for\s+([^.!?\n]{3,120})", text, re.I)
        buyer = match[1].strip() if match else ""
    if not job:
        match = re.search(r"\b(?:helps?|enables?)\s+(.{3,100}?)\s+to\s+([^.!?\n]{5,170})", text, re.I)
        if match:
            buyer = buyer or match[1].strip()
            job = match[2].strip()
    if not job:
        match = re.search(r"\b(?:an?|this|the)\s+(?:\w+\s+){0,4}"
                          r"(?:worksheet|template|tool|calculator|framework|checklist|workflow)"
                          r"\s+(?:for|to)\s+([^.!?\n]{5,170})", text, re.I)
        if match:
            job = match[1].strip()
    if not job:
        match = re.search(r"\b(?:offer|workflow|decision rule)\b[^.!?\n]{0,50}\bstress-test\b", text, re.I)
        if match:
            job = "stress-test an offer, workflow, or decision rule"
    if not buyer and "stress-test" in job.lower():
        job = "stress-test an offer, workflow, or decision rule"
        buyer = "Business owners and operations leads"
    rights_text = field(text, r"usage rights|rights|copyright status").strip(".").lower()
    rights = {
        "original": "Original", "licensed for this offer": "Licensed for this offer",
        "third-party material": "Third-party material", "third-party": "Third-party material",
    }.get(rights_text, "Unclear")
    test, test_currency = money(field(text, r"test price(?: per sale)?|proposed price|asking price for this offer"))
    cost, cost_currency = money(field(text, r"variable cost(?: per sale)?|unit cost|delivery cost per sale"))
    sales_text = field(text, r"expected (?:number of )?sales|projected units|sales assumption")
    sales_match = re.match(r"([\d,]+)(?=\s|$)", sales_text)
    sales = int(sales_match[1].replace(",", "")) if sales_match else None
    declared = field(text, "currency").strip(".").upper()
    tokens = re.findall(CURRENCY, text, re.I)
    currencies = {CODES.get(unit, unit) for unit in map(str.upper, tokens)}
    currency = declared if declared in {"INR", "USD", "EUR", "GBP"} else (
        test_currency or cost_currency or (next(iter(currencies)) if len(currencies) == 1 else None)
    )
    test = test if test and test <= 1e9 and test_currency in {None, currency} else None
    cost = cost if cost is not None and cost <= 1e9 and cost_currency in {None, currency} else None
    sales = sales if sales is not None and sales <= 1e6 else None
    evidence = []
    for line in text.splitlines():
        match = re.match(r"^\s*(?:[-*•]\s*)?"
                         r"(paid (?:sale(?: or pilot)?|pilot|invoice)|comparable (?:asking )?price)"
                         r"\s*[:=–—-]\s*(.+)", line, re.I)
        if not match:
            continue
        amount, unit = money(match[2])
        if amount and amount <= 1e9 and unit in {None, currency}:
            evidence.append({"kind": "Paid sale or pilot" if match[1].lower().startswith("paid") else
                             "Comparable asking price", "amount": amount, "source": line.strip()[:240]})
    evidence = evidence[:30]
    paid = sum(row["kind"] == "Paid sale or pilot" for row in evidence)
    steps = len(re.findall(r"(?im)^\s*(?:step\s+)?\d+[.) :]\s*\S", text))
    example = bool(re.search(r"\b(?:worked example|sample output|example result)\b", text, re.I))
    distinct = bool(field(text, r"differentiator|unique feature|advantage over alternatives"))
    reusable = asset != "Guide" and bool(re.search(r"\b(?:reus\w*|duplicat\w*|repeat\w*|editable)\b", text, re.I))
    ratings = {
        "Buyer pain": 3 if job and buyer else 2 if job else 0,
        "Usability": 4 if steps >= 3 and example else 3 if steps >= 3 else 2 if asset != "Guide" else 1,
        "Differentiation": 3 if distinct else 0,
        "Demand evidence": min(5, paid + 2) if paid else 1 if evidence else 0,
        "Repeatability": 4 if reusable and steps >= 3 else 3 if reusable else 1 if steps else 0,
    }
    return {"buyer": buyer, "job": job, "rights": rights, "currency": currency or "INR",
            "testPrice": test, "cost": cost, "sales": sales, "evidence": evidence,
            "ratings": ratings}
