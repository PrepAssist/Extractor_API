from app.retrieval.query import normalize_query
from app.retrieval.embedding import embed_query
from app.retrieval.pinecone_search import search
from app.retrieval.reranker import rerank
from app.retrieval.context import build_context
from app.retrieval.prompt import build_prompt
from app.retrieval.response import generate


def ask(

    question,

    namespace

):

    question = normalize_query(question)

    vector = embed_query(question)

    results = search(

        vector,

        namespace

    )

    matches = rerank(results.matches)

    context = build_context(matches)

    prompt = build_prompt(

        context,

        question

    )

    answer = generate(prompt)

    return answer
