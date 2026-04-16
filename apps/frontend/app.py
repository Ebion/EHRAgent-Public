import os

import streamlit as st

from api_client import list_patients, send_chat_message


st.set_page_config(page_title="EHRAgent Chat (Baseline)", layout="centered")

st.title("EHRAgent – EHR Chatbot (Baseline)")
st.caption("Baseline scaffold: Streamlit → FastAPI → OpenAI SDK (connectivity check).")

backend_url = os.getenv("BACKEND_URL", "http://localhost:8000")
st.sidebar.markdown("### Settings")
st.sidebar.write(f"Backend: `{backend_url}`")

try:
    _patients = list_patients()
except Exception:
    _patients = []

patient_id = st.sidebar.selectbox(
    "Patient",
    options=[p["patient_id"] for p in _patients],
    format_func=lambda pid: next(
        (
            f"{p['name']} ({p['patient_id']})"
            for p in _patients
            if p["patient_id"] == pid
        ),
        pid,
    ),
)

if st.sidebar.button("Clear chat"):
    st.session_state.messages = []
    st.rerun()

if "messages" not in st.session_state:
    st.session_state.messages = []

for m in st.session_state.messages:
    with st.chat_message(m["role"]):
        st.markdown(m["content"])

prompt = st.chat_input("Type a message")
if prompt:
    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)

    with st.chat_message("assistant"):
        with st.spinner("Thinking..."):
            try:
                # Send all prior turns as history (exclude the message just appended).
                history = st.session_state.messages[:-1]
                result = send_chat_message(
                    prompt, patient_id=patient_id, history=history
                )
                st.markdown(result.reply)
                st.caption(f"model: {result.model}")
                st.session_state.messages.append(
                    {"role": "assistant", "content": result.reply}
                )
            except Exception as e:
                st.error(f"Backend error: {e}")
