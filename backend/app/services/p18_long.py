"""Case-local hierarchical evidence retrieval, with bounded, traceable output."""

from collections import Counter, defaultdict

from . import dossier_analysis, p17_argument

MAX_DOCS = 12
MAX_ITEMS = 24
MAX_PAIRS = 12


def analyze(query, passages, data):
    counts = Counter()
    characters = Counter()
    for p in passages:
        if "seam" not in p:
            counts[p["document_id"]] += 1
            characters[p["document_id"]] += len(p["text"])

    def document(pid):
        return passages[pid - 1]["document_id"]

    ranked = dossier_analysis.search(passages, query, limit=len(passages))
    direct = {h["passage_id"] for h in ranked}
    groups = defaultdict(list)
    for h in ranked:
        pid = h["passage_id"]
        groups[document(pid)].append(pid)
    # The strongest hit determines file rank. A long file cannot win by repetition.
    heads = [rows[0] for rows in groups.values()]
    # A matched segment can contain unrelated transactions. Require one endpoint
    # of each indexed discrepancy to match at sentence granularity too.
    sentences = []
    for index, event in enumerate(data["events"]):
        pid = event["passage_id"]
        if pid in direct:
            part = passages[pid - 1]
            start = event["start"] - part["start"]
            end = event["end"] - part["start"]
            sentences.append({"id": index, "text": part["text"][start:end]})
    anchors = {
        hit["passage_id"] for hit in dossier_analysis.search(sentences, query, limit=len(sentences))
    }
    links = {}
    excluded = set()
    for pair in data["conflicts"]:
        a, b = (data["events"][pair[k]]["passage_id"] for k in ("left", "right"))
        if a == b or document(a) == document(b) or not direct.intersection((a, b)):
            continue
        key = tuple(sorted((a, b)))
        if pair["decision"] == "distinct":
            excluded.add(key)
            continue
        if pair["left"] not in anchors and pair["right"] not in anchors:
            continue
        event_key = (key, pair["reason"])
        if event_key not in links or pair["decision"] == "open":
            links[event_key] = {
                "left": a,
                "right": b,
                "reason": pair["reason"],
                "decision": pair["decision"],
            }
    # Look beyond role-filtered hits for denials. Bound extra scans independently of corpus size.
    known = {key for key, _ in links} | excluded
    for pid in heads[:4]:
        for extra in p17_argument.counter_passages(query, passages, [{"passage_id": pid}]):
            other = extra["passage_id"]
            key = tuple(sorted((pid, other)))
            if document(other) != document(pid) and key not in known:
                links[key, "payment"] = {
                    "left": pid,
                    "right": other,
                    "reason": "同额款项收付表述相反",
                    "decision": "open",
                }
                known.add(key)

    selected = {}
    docs = {}

    def include(pid):
        doc = document(pid)
        if len(selected) >= MAX_ITEMS or (doc not in docs and len(docs) >= MAX_DOCS):
            return
        selected[pid] = None
        docs.setdefault(doc, [])
        if pid not in docs[doc]:
            docs[doc].append(pid)

    # Reserve space for opposite evidence before filling the remaining document slots.
    for pid in heads[:4]:
        include(pid)
    ordered = sorted(
        links.values(),
        key=lambda x: (x["decision"] != "open", not bool(set(heads[:4]) & {x["left"], x["right"]})),
    )
    for link in ordered:
        if len(selected) >= 8:
            break
        if link["left"] in selected or link["right"] in selected:
            include(link["left"])
            include(link["right"])
    for pid in heads:
        include(pid)
    for level in range(1, MAX_ITEMS):
        for doc in docs:
            rows = groups.get(doc, [])
            if len(rows) > level:
                include(rows[level])
        if len(selected) >= MAX_ITEMS:
            break
    shown = [p for p in ordered if p["left"] in selected and p["right"] in selected][:MAX_PAIRS]
    topics = defaultdict(Counter)
    for event in data["events"]:
        if event["passage_id"] in selected:
            topics[document(event["passage_id"])][event["topic"] + " · " + event["stance"]] += 1
    return {
        "documents": len(counts),
        "segments": sum(counts.values()),
        "characters": sum(characters.values()),
        "windows": len(passages) - sum(counts.values()),
        "matched_documents": len(groups),
        "omitted_documents": len(groups.keys() - docs.keys()),
        "omitted_hits": len(direct - selected.keys()),
        "limited": data["limited"],
        "omitted_pairs": len(ordered) - len(shown),
        "pairs": shown,
        "summaries": [
            {
                "document_id": doc,
                "segments": counts[doc],
                "characters": characters[doc],
                "matches": len(groups.get(doc, [])),
                "ids": ids,
                "signals": [f"{k} × {v}" for k, v in topics[doc].most_common(4)],
            }
            for doc, ids in docs.items()
        ],
        "items": [{"passage_id": pid, "direct": pid in direct} for pid in selected],
    }
