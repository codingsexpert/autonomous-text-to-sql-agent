import os
import uuid
import streamlit as st
from dotenv import load_dotenv
from langchain_core.messages import HumanMessage, AIMessage
from audio_recorder_streamlit import audio_recorder

from main import (
    DB_PATH,
    make_llm,
    load_schema,
    run_agent_query,
    analyze_query_performance,
    transcribe_audio,
    get_query_cache,
)
from core.sql_guard import open_readonly_connection
from core.charts import build_auto_chart
from db_logs import log_chat, get_observability_summary
from models import MODELS

# Load environment variables
load_dotenv()

st.set_page_config(page_title="Text-to-SQL Agent", layout="wide")

st.markdown("""
<style>
    #MainMenu {visibility: hidden;}
    footer {visibility: hidden;}
    header {visibility: hidden;}
    .block-container {
        padding-top: 2rem;
        padding-bottom: 2rem;
    }
</style>
""", unsafe_allow_html=True)

st.title("Autonomous Text-to-SQL Agent")
st.markdown(
    "Ask a question in plain English or use Voice commands. "
    "The agent validates SQL as read-only (AST + SQLite `mode=ro`), self-heals syntax and empty-result errors, "
    "and grounds performance analysis in real `EXPLAIN QUERY PLAN` output."
)

# Sidebar for configuration & observability
with st.sidebar:
    st.header("Voice Command")
    st.markdown("Click the microphone to speak your query:")
    audio_bytes = audio_recorder(
        text="",
        icon_size="2x",
        icon_name="microphone",
        neutral_color="#d1d5db",
        recording_color="#ef4444",
    )

    st.markdown("---")
    st.header("Configuration")

    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        st.error("Missing GROQ_API_KEY. Please add it to your .env file in this directory.")
        st.stop()

    model_options = {name: slug for name, slug in MODELS}
    selected_model_name = st.selectbox("Select AI Model", options=list(model_options.keys()))
    selected_slug = model_options[selected_model_name]
    use_cache = st.toggle("Enable Query Cache", value=True)
    st.info(f"Model: `{selected_slug}`")

    col_a, col_b = st.columns(2)
    with col_a:
        if st.button("Clear Chat", use_container_width=True):
            st.session_state.messages = []
            st.session_state.lc_history = []
            st.rerun()
    with col_b:
        if st.button("Clear Cache", use_container_width=True):
            get_query_cache().clear()
            st.toast("Query cache cleared.")

    st.markdown("---")
    st.header("Observability")
    obs = get_observability_summary()
    cache_stats = get_query_cache().stats()
    m1, m2 = st.columns(2)
    m1.metric("Queries", obs["total_queries"])
    m2.metric("Cache Hit %", f"{obs['cache_hit_rate']:.0f}%")
    m3, m4 = st.columns(2)
    m3.metric("Avg LLM", f"{obs['avg_llm_ms']:.0f} ms")
    m4.metric("Avg DB", f"{obs['avg_db_ms']:.1f} ms")
    st.caption(f"Cache entries: {cache_stats['entries']} | Total hits: {cache_stats['total_hits']} | Avg retries: {obs['avg_retries']:.2f}")

    st.markdown("---")
    st.markdown("**Powered by:**\n- LangChain + Groq\n- SQLite (`mode=ro`) + `sqlparse`\n- Plotly + Streamlit")

# Initialize session state
if "messages" not in st.session_state:
    st.session_state.messages = []
if "lc_history" not in st.session_state:
    st.session_state.lc_history = []
if "session_id" not in st.session_state:
    st.session_state.session_id = str(uuid.uuid4())

# Render chat history
for idx, msg in enumerate(st.session_state.messages):
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])
        if "sql" in msg:
            st.code(msg["sql"], language="sql")
        if "df" in msg and msg["df"] is not None:
            st.dataframe(msg["df"], use_container_width=True)
        if "fig" in msg and msg["fig"] is not None:
            st.plotly_chart(msg["fig"], use_container_width=True)

        if msg["role"] == "assistant" and "sql" in msg and msg.get("df") is not None:
            if msg.get("insights"):
                with st.expander("Query Performance Insights (Real EXPLAIN QUERY PLAN)"):
                    st.markdown(msg["insights"])
            else:
                if st.button("Analyze Query Performance", key=f"analyze_{idx}"):
                    with st.spinner("Running EXPLAIN QUERY PLAN and analyzing..."):
                        conn = open_readonly_connection(DB_PATH)
                        try:
                            llm = make_llm(selected_slug)
                            schema = load_schema(conn=conn, enriched=True)
                            insights = analyze_query_performance(msg["sql"], schema, llm, conn=conn)
                            msg["insights"] = insights
                            log_chat(st.session_state.session_id, "system", f"Insights generated: {insights}")
                        finally:
                            conn.close()
                        st.rerun()

# Accept text or voice input
prompt = st.chat_input("Ask a question about IPL (2021-2024)...")

if audio_bytes and audio_bytes != st.session_state.get("last_audio_bytes"):
    st.session_state.last_audio_bytes = audio_bytes
    with st.spinner("Transcribing audio..."):
        prompt = transcribe_audio(audio_bytes)

if prompt:
    with st.chat_message("user"):
        st.markdown(prompt)

    st.session_state.messages.append({"role": "user", "content": prompt})
    log_chat(st.session_state.session_id, "user", prompt)

    with st.chat_message("assistant"):
        with st.spinner("Agent is working (Validating, generating SQL, running & self-healing)..."):
            conn = open_readonly_connection(DB_PATH)
            try:
                llm = make_llm(selected_slug)
                schema = load_schema(conn=conn, enriched=True)

                res = run_agent_query(
                    question=prompt,
                    schema=schema,
                    llm=llm,
                    conn=conn,
                    chat_history=st.session_state.lc_history,
                    use_cache=use_cache,
                    model_slug=selected_slug,
                )

                sql = res["sql"]
                df = res["df"]
                retries = res["retries"]
                db_ms = res["db_time_ms"]
                llm_ms = res["llm_time_ms"]
                is_cached = res["is_cached"]
                err = res["error"]
                used_model = res["model_used"]

                if df is not None:
                    if is_cached:
                        response_text = (
                            f"**Cache Hit!** DB: `{db_ms:.2f} ms` | LLM: `{llm_ms:.0f} ms` "
                            f"| Rows: `{len(df)}`"
                        )
                    else:
                        extra = " (incl. empty-result self-heal)" if res["empty_retry_used"] else ""
                        fallback_note = f" | Fallback: `{used_model}`" if used_model != selected_slug else ""
                        response_text = (
                            f"Success! LLM: `{llm_ms:.0f} ms` | DB: `{db_ms:.2f} ms` "
                            f"| Retries: `{retries}`{extra}{fallback_note} | Rows: `{len(df)}`"
                        )

                    if res["rewritten_question"] and res["rewritten_question"] != prompt:
                        st.caption(f"Rewritten standalone query: *{res['rewritten_question']}*")

                    st.success(response_text)
                    st.code(sql, language="sql")
                    st.dataframe(df, use_container_width=True)

                    fig = build_auto_chart(df)
                    if fig is not None:
                        st.plotly_chart(fig, use_container_width=True)

                    st.session_state.messages.append({
                        "role": "assistant",
                        "content": response_text,
                        "sql": sql,
                        "df": df,
                        "fig": fig,
                        "insights": None,
                    })
                    log_chat(
                        st.session_state.session_id,
                        "assistant",
                        response_text,
                        sql_generated=sql,
                        model_slug=used_model,
                        llm_time_ms=llm_ms,
                        db_time_ms=db_ms,
                        retries=retries,
                        is_cached=is_cached,
                    )

                    # Keep bounded sliding window for conversational context
                    st.session_state.lc_history.append(HumanMessage(content=prompt))
                    st.session_state.lc_history.append(AIMessage(content=sql))
                else:
                    error_text = f"Failed to generate valid read-only SQL within retry limit.\nError: {err}"
                    st.error(error_text)
                    st.code(sql, language="sql")
                    st.session_state.messages.append({
                        "role": "assistant",
                        "content": error_text,
                        "sql": sql,
                    })
            except Exception as e:
                st.error(f"An unexpected error occurred: {e}")
            finally:
                conn.close()
