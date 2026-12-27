from ragas.llms import LangchainLLMWrapper
from ragas.embeddings import LangchainEmbeddingsWrapper
from langchain_groq import ChatGroq
from sentence_transformers import SentenceTransformer

import numpy as np
from dotenv import load_dotenv
from groq import Groq

load_dotenv()

evaluator_llm = LangchainLLMWrapper(ChatGroq(model="openai/gpt-oss-20b"))
evaluator_embeddings = LangchainEmbeddingsWrapper(
    SentenceTransformer("BAAI/bge-small-en-v1.5")
)