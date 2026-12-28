# Day4/dashboard.py — Streamlit LLM observability dashboard
import json
import os
import pandas as pd
import streamlit as st

LOG_PATH = os.path.join(os.path.dirname(__file__), "logs.jsonl")

st.set_page_config(page_title="Day4 LLM Observability", layout="wide")
st.title("Day 4 — LLM Observability Dashboard")

if not os.path.exists(LOG_PATH):
    st.warning("No logs.jsonl yet — run ask() first.")
    st.stop()

rows = [json.loads(line) for line in open(LOG_PATH, encoding="utf-8") if line.strip()]
df = pd.DataFrame(rows)

col1, col2, col3, col4 = st.columns(4)
col1.metric("Total calls", len(df))
col2.metric("p95 latency (ms)", f"{df['latency_ms'].quantile(0.95):.0f}")
col3.metric("Total tokens", int((df.get("prompt_tokens", 0).fillna(0) + df.get("completion_tokens", 0).fillna(0)).sum()))
col4.metric("Avg citations/call", f"{df.get('citation_count', 0).mean():.1f}")

st.subheader("Latency per call (ms)")
st.bar_chart(df.set_index("timestamp")["latency_ms"])

st.subheader("Tokens per call")
token_cols = [c for c in ["prompt_tokens", "completion_tokens"] if c in df.columns]
if token_cols:
    st.line_chart(df.set_index("timestamp")[token_cols].fillna(0))

st.subheader("Calls per model")
if "model" in df.columns:
    st.bar_chart(df["model"].value_counts())

st.subheader("Citation count distribution")
if "citation_count" in df.columns:
    st.bar_chart(df["citation_count"].value_counts().sort_index())

st.subheader("Raw logs")
st.dataframe(df)