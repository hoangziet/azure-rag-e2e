import React, { useEffect, useMemo, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import ReactMarkdown from "react-markdown";
import "./styles.css";

const API_BASE = "/api";
const CITATION_PATTERN = /\[[^\[\]\n]+,\s*page\s+\d+,\s*chunk\s+\d+\]/g;
const SUGGESTED_QUESTIONS = [
  "What files do you have?",
  "Summarize the indexed documents.",
  "Which document contains salary information?",
  "What can you tell me about the transport ticket?",
];

async function requestJson(path, options = {}) {
  const response = await fetch(`${API_BASE}${path}`, options);
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(payload.detail || payload.message || `HTTP ${response.status}`);
  }
  return payload;
}

function citationKey(citation) {
  return citation.replace(/\s+/g, " ").trim();
}

function CitationChip({ citation, detail }) {
  const preview = detail?.content || "No preview available.";
  return (
    <span className="citation-chip" tabIndex="0">
      {citation}
      <span className="citation-popover">
        <span className="citation-title">
          {detail?.source_blob || citation}
          {detail ? ` - page ${detail.page_number} - chunk ${detail.chunk_index}` : ""}
        </span>
        <span className="citation-preview">{preview}</span>
      </span>
    </span>
  );
}

function MarkdownWithCitations({ text, citationDetails = [] }) {
  const detailsByCitation = useMemo(() => {
    const entries = citationDetails.map((detail) => [citationKey(detail.citation), detail]);
    return new Map(entries);
  }, [citationDetails]);

  const parts = [];
  let lastIndex = 0;
  for (const match of text.matchAll(CITATION_PATTERN)) {
    const citation = match[0];
    if (match.index > lastIndex) {
      parts.push({ type: "markdown", text: text.slice(lastIndex, match.index) });
    }
    parts.push({
      type: "citation",
      text: citation,
      detail: detailsByCitation.get(citationKey(citation)),
    });
    lastIndex = match.index + citation.length;
  }
  if (lastIndex < text.length) {
    parts.push({ type: "markdown", text: text.slice(lastIndex) });
  }

  return (
    <div className="answer-content">
      {parts.map((part, index) =>
        part.type === "citation" ? (
          <CitationChip key={`${part.text}-${index}`} citation={part.text} detail={part.detail} />
        ) : (
          <ReactMarkdown key={index}>{part.text}</ReactMarkdown>
        ),
      )}
    </div>
  );
}

function Sidebar({ corpus, onRefresh, onUpload, uploading }) {
  const [file, setFile] = useState(null);
  const documents = corpus?.overview?.documents || [];

  async function submitUpload(event) {
    event.preventDefault();
    if (!file) return;
    await onUpload(file);
    setFile(null);
    event.target.reset();
  }

  return (
    <aside className="sidebar">
      <div className="brand-block">
        <span className="brand-mark">RAG</span>
        <div>
          <h1>Azure RAG Agent</h1>
          <p>Knowledge base chat</p>
        </div>
      </div>

      <form className="upload-panel" onSubmit={submitUpload}>
        <label className="section-label" htmlFor="file-upload">
          Upload document
        </label>
        <input
          id="file-upload"
          type="file"
          accept=".pdf,.txt,.docx"
          onChange={(event) => setFile(event.target.files?.[0] || null)}
        />
        <button className="primary-button" type="submit" disabled={!file || uploading}>
          {uploading ? "Uploading..." : "Upload and ingest"}
        </button>
        <p className="helper-text">PDF, TXT, DOCX - max 200MB per file</p>
      </form>

      <section className="documents-panel">
        <div className="panel-heading">
          <div>
            <span className="section-label">Knowledge base</span>
            <strong>{documents.length} indexed files</strong>
          </div>
          <button className="icon-button" type="button" onClick={onRefresh} aria-label="Refresh documents">
            Refresh
          </button>
        </div>

        <div className="document-list">
          {documents.length === 0 ? (
            <p className="empty-copy">No indexed documents yet.</p>
          ) : (
            documents.map((document) => (
              <article className="document-row" key={document.source_blob}>
                <strong>{document.document_title || document.source_blob}</strong>
                {document.document_summary ? <p>{document.document_summary}</p> : null}
              </article>
            ))
          )}
        </div>
      </section>
    </aside>
  );
}

function SuggestedQuestions({ onSelect }) {
  return (
    <div className="suggested-questions">
      {SUGGESTED_QUESTIONS.map((question) => (
        <button type="button" key={question} onClick={() => onSelect(question)}>
          {question}
        </button>
      ))}
    </div>
  );
}

function MessageBubble({ message }) {
  const isAssistant = message.role === "assistant";
  return (
    <article className={`message-row ${message.role}`}>
      <div className="message-avatar">{isAssistant ? "AI" : "You"}</div>
      <div className="message-bubble">
        {isAssistant ? (
          <MarkdownWithCitations text={message.content} citationDetails={message.citationDetails} />
        ) : (
          <p>{message.content}</p>
        )}
      </div>
    </article>
  );
}

function App() {
  const [corpus, setCorpus] = useState({ overview: { documents: [] } });
  const [messages, setMessages] = useState([]);
  const [prompt, setPrompt] = useState("");
  const [isThinking, setIsThinking] = useState(false);
  const [uploading, setUploading] = useState(false);
  const scrollRef = useRef(null);

  async function refreshCorpus() {
    try {
      const payload = await requestJson("/corpus");
      setCorpus(payload);
    } catch (error) {
      console.error("Could not load documents:", error);
    }
  }

  async function uploadDocument(file) {
    setUploading(true);
    try {
      const formData = new FormData();
      formData.append("file", file);
      await requestJson("/upload", {
        method: "POST",
        body: formData,
      });
      await refreshCorpus();
    } catch (error) {
      console.error("Upload failed:", error);
    } finally {
      setUploading(false);
    }
  }

  async function askQuestion(question) {
    const query = question.trim();
    if (!query || isThinking) return;

    const userMessage = { role: "user", content: query };
    const history = messages.map((message) => ({
      role: message.role,
      content: message.content,
    }));

    setMessages((current) => [...current, userMessage]);
    setPrompt("");
    setIsThinking(true);

    try {
      const payload = await requestJson("/strategy", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ query, history }),
      });
      setMessages((current) => [
        ...current,
        {
          role: "assistant",
          content: payload.answer || "",
          citations: payload.citations || [],
          citationDetails: payload.citation_details || [],
        },
      ]);
    } catch (error) {
      console.error("Question failed:", error);
    } finally {
      setIsThinking(false);
    }
  }

  async function submitQuestion(event) {
    event.preventDefault();
    await askQuestion(prompt);
  }

  useEffect(() => {
    refreshCorpus();
  }, []);

  useEffect(() => {
    scrollRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages, isThinking]);

  return (
    <div className="app-layout">
      <Sidebar
        corpus={corpus}
        onRefresh={refreshCorpus}
        onUpload={uploadDocument}
        uploading={uploading}
      />

      <main className="workspace">
        <section className="chat-surface">
          {messages.length === 0 ? (
            <div className="empty-state">
              <h3>Ask a question</h3>
              <SuggestedQuestions onSelect={askQuestion} />
            </div>
          ) : (
            messages.map((message, index) => <MessageBubble key={`${message.role}-${index}`} message={message} />)
          )}

          {isThinking ? (
            <article className="message-row assistant">
              <div className="message-avatar">AI</div>
              <div className="message-bubble typing">
                <span />
                <span />
                <span />
              </div>
            </article>
          ) : null}
          <div ref={scrollRef} />
        </section>

        <form className="composer" onSubmit={submitQuestion}>
          <textarea
            value={prompt}
            onChange={(event) => setPrompt(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter" && !event.shiftKey) {
                event.preventDefault();
                submitQuestion(event);
              }
            }}
            placeholder="Ask a question about the indexed documents..."
            rows={1}
          />
          <button type="submit" disabled={!prompt.trim() || isThinking}>
            Send
          </button>
        </form>
      </main>
    </div>
  );
}

createRoot(document.getElementById("root")).render(<App />);
