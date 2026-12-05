import re

from .generation import PROVIDER_ERRORS
from .providers import LocalHashEmbedder, OpenAICompatibleProvider, cosine


def model_id(embedder):
    suffix = "|nomic-search-v1" if embedder.model.startswith("nomic-embed-text") else ""
    return f"{embedder.base_url}|{embedder.model}|{embedder.dimensions}{suffix}"


def index_document(store, document, embedder):
    if not document.share_with_provider or not isinstance(embedder, OpenAICompatibleProvider):
        return False
    analysis = document.analysis or {}
    problem = " ".join(analysis[key]["evidence_span"] for key in ("problem", "trigger", "failure_mechanism")
                       if analysis.get(key))
    action = " ".join(item["evidence_span"] for item in analysis.get("actions", []))
    mechanism = " ".join(analysis[key]["evidence_span"] for key in ("failure_mechanism", "solution_mechanism")
                         if analysis.get(key))
    if not mechanism:
        mechanism = " ".join(c.quote for exp in store.experiences.values()
                             if exp.failure_mechanism or exp.solution_mechanism
                             for c in exp.citations if c.document_id == document.id)
    model = model_id(embedder)
    existing = store.vector_inventory([document.id], model) if store.vector_inventory else set()
    sources = {"problem": problem or document.content, "action": action or document.content}
    if mechanism:
        sources["mechanism"] = mechanism
    prefix = "search_document: " if embedder.model.startswith("nomic-embed-text") else ""
    vectors = {}
    computed = {}
    try:
        for kind, source in sources.items():
            key = (document.id, kind, model)
            if (document.id, kind) not in existing and key not in store.vectors:
                text = prefix + source[:6000]
                if text not in computed:
                    computed[text] = embedder.embed(text)
                vectors[key] = computed[text]
    except PROVIDER_ERRORS:
        return False
    store.vectors.update(vectors)
    return True


def tokens(text):
    return set(re.findall(r"[a-z0-9]+", text.casefold())) - {
        "the", "and", "for", "why", "what", "did", "was", "were", "this", "that", "how", "with", "after",
    }


def rank_documents(store, document_ids, question, embedder, *,
                   representations=("problem", "action", "mechanism"), semantic_only=False):
    documents = [store.documents[key] for key in dict.fromkeys(document_ids)]
    if not documents:
        return [], "local_hash"
    terms = tokens(question)
    texts = {doc.id: f"{doc.project} {doc.title} {doc.content}" for doc in documents}
    for experience in store.experiences.values():
        if experience.citations and (key := experience.citations[0].document_id) in texts:
            texts[key] += " " + " ".join(filter(None, (experience.service, experience.problem,
                                                       experience.root_cause, experience.failed_action)))
    lexical = sorted(texts, key=lambda key: (-len(terms & tokens(texts[key])), key))
    rankings = [[] if semantic_only else [key for key in lexical if len(terms & tokens(texts[key])) >= 2]]
    mode = "local_hash"
    if isinstance(embedder, OpenAICompatibleProvider):
        published = [doc.id for doc in documents if doc.share_with_provider]
        model = model_id(embedder)
        if store.vector_inventory and published:
            inventory = store.vector_inventory(published, model)
            published = sorted({key for key, _ in inventory})
        try:
            query = list(embedder.embed_query(question)) if published else []
            for kind in representations:
                if store.vector_search and published:
                    hits = store.vector_search(query, model, published, kind)
                    hits.extend((key, 1 - cosine(query, store.vectors[(key, kind, model)]))
                                for key in published if (key, kind, model) in store.vectors)
                    hits.sort(key=lambda item: (item[1], item[0]))
                else:
                    hits = sorted(((key, 1 - cosine(query, store.vectors[(key, kind, model)]))
                                   for key in published if (key, kind, model) in store.vectors),
                                  key=lambda item: (item[1], item[0]))
                rankings.append([key for key, distance in hits if distance <= 0.45])
            if any(rankings[1:]):
                mode = "pgvector" if store.vector_search else "semantic_memory"
        except PROVIDER_ERRORS:
            rankings = rankings[:1]
    if mode == "local_hash":
        local = LocalHashEmbedder()
        query = local.embed(question)
        rankings.append(sorted(rankings[0], key=lambda key: -cosine(query, local.embed(texts[key]))))
    scores = {}
    for ranking in rankings:
        for rank, key in enumerate(ranking, 1):
            scores[key] = scores.get(key, 0) + 1 / (60 + rank)
    return sorted(scores, key=lambda key: (-scores[key], key))[:12], mode
