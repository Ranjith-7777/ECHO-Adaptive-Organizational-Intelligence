import re

from .generation import PROVIDER_ERRORS
from .providers import LocalHashEmbedder, OpenAICompatibleProvider, cosine


def model_id(embedder):
    return f"{embedder.base_url}|{embedder.model}|{embedder.dimensions}"


def index_document(store, document, embedder):
    if not document.share_with_provider or not isinstance(embedder, OpenAICompatibleProvider):
        return
    analysis = document.analysis or {}
    problem = " ".join(analysis[key]["evidence_span"] for key in ("problem", "trigger", "failure_mechanism")
                       if analysis.get(key))
    action = " ".join(item["evidence_span"] for item in analysis.get("actions", []))
    vectors = {}
    try:
        for kind, source in (("problem", problem or document.content), ("action", action or document.content)):
            vectors[(document.id, kind, model_id(embedder))] = embedder.embed(source[:8000])
    except PROVIDER_ERRORS:
        return
    store.vectors.update(vectors)


def tokens(text):
    return set(re.findall(r"[a-z0-9]+", text.casefold())) - {
        "the", "and", "for", "why", "what", "did", "was", "were", "this", "that", "how", "with", "after",
    }


def rank_documents(store, document_ids, question, embedder):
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
    rankings = [[key for key in lexical if len(terms & tokens(texts[key])) >= 2]]
    mode = "local_hash"
    if isinstance(embedder, OpenAICompatibleProvider):
        published = [doc.id for doc in documents if doc.share_with_provider]
        try:
            query = embedder.embed(question) if published else []
            model = model_id(embedder)
            for kind in ("problem", "action"):
                if store.vector_search and published:
                    hits = store.vector_search(query, model, published, kind)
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
    return sorted(scores, key=lambda key: (-scores[key], key)), mode
