# Day1/main.py
from fastapi import FastAPI
from pydantic import BaseModel
from rag import ask as rag_ask

app = FastAPI(title="Day1 RAG")


class AskRequest(BaseModel):
    question: str
    k: int = 4


@app.post("/ask")
def ask(req: AskRequest):
    return rag_ask(req.question, k=req.k)