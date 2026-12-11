"""Extract draft offer inputs from the document without external lookups."""
import re
from statistics import median

from catalogue import match as match_catalogue

CURRENCY = r"(?:(?<![A-Za-z])(?:INR|USD|GBP|EUR)(?![A-Za-z])|₹|\$|£|€)"
AMOUNT = r"(?:\d[\d,]*(?:\.\d{1,2})?)"
CODES = {"₹": "INR", "$": "USD", "£": "GBP", "€": "EUR"}


# Starting test-price bands for one delivery of each offer, in local currency.
# These are editable pricing assumptions and do not come from market data.
PRICE_BANDS = {
    "INR": {"Framework": (3000, 12000), "Calculator": (5000, 20000),
            "Workflow": (8000, 30000), "Checklist": (199, 999),
            "Template": (399, 1999), "Script": (499, 2499),
            "Dataset": (2500, 15000), "Guide": (299, 1499)},
    "USD": {"Framework": (75, 300), "Calculator": (125, 500),
            "Workflow": (200, 750), "Checklist": (5, 25),
            "Template": (10, 50), "Script": (15, 65),
            "Dataset": (60, 375), "Guide": (8, 40)},
}
PRICE_BANDS["EUR"] = PRICE_BANDS["USD"]
PRICE_BANDS["GBP"] = PRICE_BANDS["USD"]


# Unit targets for a 30-day test and cost allowances as shares of the offer price.
SCENARIO_DEFAULTS = {
    "Framework": (2, 0.35), "Calculator": (2, 0.40), "Workflow": (1, 0.45),
    "Checklist": (10, 0.10), "Template": (10, 0.10), "Script": (8, 0.12),
    "Dataset": (2, 0.25), "Guide": (8, 0.10),
}


def offer_price(asset, currency, ratings, evidence, stated=None, benchmark=None):
    if stated is not None:
        return {"amount": stated, "range": None, "basis": "Stated in document"}
    for kind, basis in (("Paid sale or pilot", "Paid prices stated in document"),
                        ("Comparable asking price", "Comparable prices stated in document")):
        amounts = [row["amount"] for row in evidence if row["kind"] == kind]
        if amounts:
            return {"amount": round(median(amounts), 2),
                    "range": [min(amounts), max(amounts)] if len(amounts) > 1 else None,
                    "basis": basis}
    low, high = PRICE_BANDS[currency][asset]
    if benchmark:
        low, high = (round(bound * benchmark["factor"]) for bound in (low, high))
    strength = sum(ratings[name] for name in
                   ("Buyer pain", "Usability", "Differentiation", "Repeatability")) / 20
    return {"amount": round(low + (high - low) * strength),
            "range": [low, high],
            "basis": "Catalogue-based test-price band" if benchmark else "General test-price band"}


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


def suggest(text, asset, single_offer=True, excerpt=""):
    offer_lines = text if single_offer else "\n".join(
        line.split("|", 1)[1] for line in text.splitlines()
        if "|" in line and line.split("|", 1)[0].strip().casefold() == asset.casefold()
    )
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
    test, test_currency = money(field(offer_lines, r"test price(?: per sale)?|proposed price|asking price for this offer"))
    cost, cost_currency = money(field(offer_lines, r"variable cost(?: per sale)?|unit cost|delivery cost per sale"))
    sales_text = field(offer_lines, r"expected (?:number of )?sales|projected units|sales assumption")
    sales_match = re.match(r"(\d[\d,]*)(?=\s|/|$)", sales_text)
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
    for line in offer_lines.splitlines():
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
    benchmark = match_catalogue(text, excerpt)
    pricing = offer_price(asset, currency or "INR", ratings, evidence, test, benchmark)
    target, cost_share = SCENARIO_DEFAULTS[asset]
    assumptions = {
        "sales": "Stated in document" if sales is not None else "30-day test target",
        "cost": "Stated in document" if cost is not None else
                f"Planning allowance · {cost_share:.0%} of test price",
        "cost_share": cost_share if cost is None else None,
    }
    sales = target if sales is None else sales
    cost = round(pricing["amount"] * cost_share, 2) if cost is None else cost
    return {"buyer": buyer, "job": job, "rights": rights, "currency": currency or "INR",
            "assumptions": assumptions,
            "testPrice": pricing["amount"], "pricing": pricing, "benchmark": benchmark, "cost": cost, "sales": sales, "evidence": evidence,
            "ratings": ratings}
