import streamlit as st
import requests
import os
import re

BACKEND_URL = os.getenv("BACKEND_URL", "http://localhost:8000")

st.set_page_config(page_title="Azure RAG Agent", layout="wide")
st.title("Azure RAG Agent")

def _escape_markdown_link_text(text):
    return text.replace("\\", "\\\\").replace("[", "\\[").replace("]", "\\]")

def _escape_markdown_title(text):
    return re.sub(r"\s+", " ", text).replace("\\", "\\\\").replace('"', '\\"')

def _citation_tooltip(detail):
    location = (
        f"{detail.get('source_blob', '')}, "
        f"page {detail.get('page_number', '')}, "
        f"chunk {detail.get('chunk_index', '')}"
    )
    content = detail.get("content", "")
    preview = content[:700] + "..." if len(content) > 700 else content
    return f"{location}\n\n{preview}".strip()

def render_answer_with_citation_tooltips(answer, citation_details):
    rendered = answer
    for detail in citation_details:
        citation = detail.get("citation")
        if not citation:
            continue
        link_text = _escape_markdown_link_text(citation)
        title = _escape_markdown_title(_citation_tooltip(detail))
        rendered = rendered.replace(citation, f"[{link_text}](# \"{title}\")")
    return rendered

st.sidebar.header("Upload Document")
uploaded_file = st.sidebar.file_uploader("Choose a document", type=["pdf", "txt", "docx"])
if uploaded_file is not None:
    if st.sidebar.button("Upload & Ingest"):
        files = {"file": (uploaded_file.name, uploaded_file.getvalue())}
        response = requests.post(f"{BACKEND_URL}/upload", files=files)
        if response.status_code == 200:
            st.sidebar.success(f"File {uploaded_file.name} uploaded successfully.")
            # Trigger ingestion
            ingest_response = requests.post(f"{BACKEND_URL}/ingest")
            if ingest_response.status_code == 200:
                st.sidebar.success("Ingestion triggered.")
        else:
            st.sidebar.error("Upload failed.")

st.header("Chat with Knowledge Base")
if "messages" not in st.session_state:
    st.session_state.messages = []

for message in st.session_state.messages:
    with st.chat_message(message["role"]):
        st.markdown(message.get("display_content", message["content"]))

if prompt := st.chat_input("Ask a question about the uploaded documents"):
    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)

    with st.chat_message("assistant"):
        with st.spinner("Thinking..."):
            try:
                history = [
                    {"role": message["role"], "content": message["content"]}
                    for message in st.session_state.messages[:-1]
                ]
                response = requests.post(
                    f"{BACKEND_URL}/strategy",
                    json={"query": prompt, "history": history},
                )
                if response.status_code == 200:
                    data = response.json()
                    answer = data.get("answer", "")
                    citations = data.get("citations", [])
                    citation_details = data.get("citation_details", [])
                    
                    display_response = render_answer_with_citation_tooltips(answer, citation_details)
                    missing_inline_citations = [
                        citation for citation in citations
                        if citation not in answer
                    ]
                    if missing_inline_citations:
                        display_response += "\n\n**Citations:**\n"
                        display_response += "\n".join(
                            render_answer_with_citation_tooltips(citation, citation_details)
                            for citation in missing_inline_citations
                        )
                    
                    st.markdown(display_response)
                    st.session_state.messages.append({
                        "role": "assistant",
                        "content": answer,
                        "display_content": display_response,
                    })
                else:
                    st.error(f"Error: {response.status_code}")
            except Exception as e:
                st.error(f"Failed to connect to backend: {e}")
