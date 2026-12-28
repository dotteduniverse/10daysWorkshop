import json, os
import pandas as pd
import streamlit as st

LOG_PATH = os.path.join(os.path.dirname(__file__), "logs.jsonl")

st.title("Day 4 — LLM Observability Dashboard")

if not os.path.exists(LOG_PATH):
    st.warning("No logs.jsonl yet — run ask() first.")
    st.stop()

rows = [json.loads(line) for line in open(LOG_PATH, encoding="utf-8") if line.strip()]
df = pd.DataFrame(rows)

st.metric("Total calls", len(df))
st.metric("p95 latency (ms)", f"{df['latency_ms'].quantile(0.95):.0f}")
st.metric("Total tokens", int((df['prompt_tokens'].fillna(0) + df['completion_tokens'].fillna(0)).sum()))
st.metric("Avg citations/call", f"{df['citation_count'].mean():.1f}")

st.subheader("Latency distribution")
st.bar_chart(df['latency_ms'])

st.subheader("Tokens per call")
st.line_chart(df[['prompt_tokens', 'completion_tokens']].fillna(0))

st.subheader("Calls per model")
st.bar_chart(df['model'].value_counts())

st.subheader("Raw logs")
st.dataframe(df)