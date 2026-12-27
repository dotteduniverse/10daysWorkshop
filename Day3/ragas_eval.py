# Day3/ragas_eval.py — runs RAGAS on rag_outputs.json + golden_dataset.json
import json
import os
import sys
import numpy as np
from dotenv import load_dotenv
from groq import Groq

load_dotenv()
from langchain_core.tracers import LangChainTracer

tracer = LangChainTracer(project_name="day3-ragas-eval")
sys.path.append(os.path.join(os.path.dirname(__file__), "..", "Day1"))

from datasets import Dataset
from ragas import evaluate
from ragas.metrics import (
    faithfulness,
    answer_relevancy,
    context_recall,
    context_precision,
)
from ragas.llms import LangchainLLMWrapper
from ragas.embeddings import LangchainEmbeddingsWrapper
from langchain_groq import ChatGroq
from sentence_transformers import SentenceTransformer

BASE = os.path.dirname(__file__)
OUTPUTS = os.path.join(BASE, "rag_outputs.json")
GOLDEN = os.path.join(BASE, "golden_dataset.json")


def main():
    outputs = json.load(open(OUTPUTS, encoding="utf-8"))
    golden = json.load(open(GOLDEN, encoding="utf-8"))

    # Build RAGAS dataset: question, answer, contexts, ground_truth
    rows = []
    for out, gold in zip(outputs, golden):
        contexts = [c["text"] if "text" in c else "" for c in out.get("citations", [])]
        # citations in rag_outputs only have source/chunk_id/score — not text.
        # If contexts are empty, RAGAS cannot compute faithfulness/context metrics.
        rows.append({
            "question": out["question"],
            "answer": out["answer"],
            "contexts": contexts,
            "ground_truth": gold["reference_answer"],
        })

    ds = Dataset.from_list(rows)

    evaluator_llm = LangchainLLMWrapper(ChatGroq(model="openai/gpt-oss-20b"))
    evaluator_embeddings = LangchainEmbeddingsWrapper(
        SentenceTransformer("BAAI/bge-small-en-v1.5")
    )

    result = evaluate(
        ds,
        metrics=[faithfulness, answer_relevancy, context_recall, context_precision],
        llm=evaluator_llm,
        embeddings=evaluator_embeddings,
        callbacks=[tracer],
    )
    print(result)
    result.to_pandas().to_csv(os.path.join(BASE, "ragas_scores.csv"), index=False)
    print("wrote ragas_scores.csv")


if __name__ == "__main__":
    main()