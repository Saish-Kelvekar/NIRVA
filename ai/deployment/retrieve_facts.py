
import argparse
import json
import math
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
FACTS_FILE = ROOT / "data" / "raw_facts.json"

# FACT021 is temporarily excluded pending source re-verification.
EXCLUDED_FACT_IDS = {"FACT021"}

STOP_WORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "can",
    "do", "does", "for", "from", "how", "i", "in", "include",
    "includes", "is", "it", "its", "me", "of", "on", "or",
    "the", "their", "there", "this", "to", "was", "what",
    "when", "where", "which", "who", "why", "with", "you",
    "your", "known", "tell", "about","state","states"
}


QUERY_EXPANSIONS = {
    "animals": [
        "wildlife", "tigers", "leopards", "elephants",
        "bison", "sambar", "deer", "bears", "boar",
        "hornbills"
    ],
    "animal": [
        "wildlife", "tigers", "leopards", "elephants",
        "bison", "sambar", "deer", "bears", "boar"
    ],
    "birds": ["bird", "hornbills"],
    "bird": ["birds", "hornbills"],
}

QUESTION_INTENTS = {
    "entry_fee": {
        "keywords": [
            "fee", "fees", "entry fee", "ticket price",
            "admission fee", "cost of entry"
        ],
        "required_terms": ["fee", "fees", "ticket", "price", "admission"]
    }
}



def tokenize(text):
    words = re.findall(r"[a-z0-9]+", text.lower())
    return [word for word in words if word not in STOP_WORDS]

def detect_question_intents(question):
    normalized_question = question.lower()
    detected_intents = []

    for intent, config in QUESTION_INTENTS.items():
        for keyword in config["keywords"]:
            pattern = r"\b" + re.escape(keyword) + r"\b"

            if re.search(pattern, normalized_question):
                detected_intents.append(intent)
                break

    return detected_intents


def has_intent_evidence(intent, facts):
    config = QUESTION_INTENTS[intent]
    required_terms = set(config["required_terms"])

    for fact in facts:
        fact_terms = set(tokenize(fact["fact"]))

        if required_terms.intersection(fact_terms):
            return True

    return False

def load_facts():
    with FACTS_FILE.open("r", encoding="utf-8") as file:
        records = json.load(file)

    return [
        fact for fact in records
        if fact.get("status") == "verified"
        and fact.get("id") not in EXCLUDED_FACT_IDS
    ]


def retrieve(question, limit=5):
    facts = load_facts()
    query_terms = set(tokenize(question))

    for term in list(query_terms):
        query_terms.update(QUERY_EXPANSIONS.get(term, []))

    # Expand broad "known for" questions into relevant Dandeli topics.
    if re.search(
        r"\b(known|famous|popular)\s+for\b",
        question.lower()
    ):
        query_terms.update({
        "activities",
        "rafting",
        "kayaking",
        "coracle",
        "safari",
        "birdwatching",
        "wildlife",
        "attractions"
        })

    if not query_terms:
        return []

    documents = []
    document_lengths = []

    for fact in facts:
        text = " ".join([
            fact.get("fact", ""),
            fact.get("category", ""),
            fact.get("topic", "")
        ])
        terms = tokenize(text)
        documents.append(terms)
        document_lengths.append(len(terms))

    total_documents = len(documents)
    average_length = sum(document_lengths) / max(total_documents, 1)

    document_frequency = {
        term: sum(1 for doc in documents if term in doc)
        for term in query_terms
    }

    k1 = 1.5
    b = 0.75
    results = []

    for fact, terms, doc_length in zip(
        facts, documents, document_lengths
    ):
        term_frequencies = {
            term: terms.count(term) for term in query_terms
        }

        score = 0.0

        for term in query_terms:
            frequency = term_frequencies[term]

            if frequency == 0:
                continue

            df = document_frequency[term]
            idf = math.log(
                1 + (total_documents - df + 0.5) / (df + 0.5)
            )

            denominator = frequency + k1 * (
                1 - b + b * doc_length / max(average_length, 1)
            )

            score += idf * (
                frequency * (k1 + 1) / denominator
            )

        if score > 0:
            results.append({
                "id": fact["id"],
                "fact": fact["fact"],
                "source": fact["source"],
                "source_url": fact["source_url"],
                "category": fact["category"],
                "score": round(score, 4)
            })

    results.sort(key=lambda item: item["score"], reverse=True)

    detected_intents = detect_question_intents(question)

    for intent in detected_intents:
        if not has_intent_evidence(intent, results):
            return []

    return results[:limit]


def main():
    parser = argparse.ArgumentParser(
        description="Retrieve verified NIRVA knowledge facts."
    )
    parser.add_argument("question", help="User question")
    parser.add_argument("--limit", type=int, default=5)
    args = parser.parse_args()

    results = retrieve(args.question, args.limit)

    print(json.dumps(results, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
