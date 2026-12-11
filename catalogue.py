"""Match uploaded offers against the 150-tool catalogue index."""
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import re

STOP = set("a an and as at against between blue by for from how in into of on or ocean out over "
           "the to under use using with through based this that which".split())
GROUPS = (
    (12, "Core strategy systems", 1.20),
    (30, "Market discovery and value innovation", 1.00),
    (47, "Manual computation", 1.15),
    (90, "Backtesting and validation", 1.25),
    (108, "Marketing and customer psychology", 1.00),
    (122, "Execution and compounding", 1.05),
    (150, "Specialized strategic applications", 1.10),
)


def fingerprint(word):
    return sha256(word.encode()).hexdigest()[:24]


def words(text):
    return [fingerprint(word) for word in re.findall(r"[a-z0-9]+", text.lower())
            if len(word) > 1 and word not in STOP]


@lru_cache(maxsize=1)
def index():
    return json.loads(Path(__file__).with_name("catalogue_index.json").read_text())


def match(text, excerpt=""):
    document = words(text)
    joined = " " + " ".join(document) + " "
    document = set(document)
    focus = words(excerpt)
    focus_joined = " " + " ".join(focus) + " "
    candidates = []
    for number, title, function in index():
        if not title:
            continue
        phrase = " " + " ".join(title) + " "
        function_overlap = len(set(function) & document)
        if len(title) >= 2 and phrase in joined:
            score = (3 if phrase in focus_joined else 2, len(title), function_overlap)
        elif len(set(title) & document) >= 2 and function_overlap >= 2:
            score = (1, function_overlap, len(set(title) & document))
        else:
            continue
        candidates.append((score, number))
    if not candidates:
        return None
    candidates.sort(reverse=True)
    score, number = candidates[0]
    if len(candidates) > 1 and candidates[1][0] == score:
        return None
    for limit, name, factor in GROUPS:
        if number <= limit:
            return {"number": number, "group": name, "factor": factor,
                    "match": "title" if score[0] >= 2 else "related purpose"}
