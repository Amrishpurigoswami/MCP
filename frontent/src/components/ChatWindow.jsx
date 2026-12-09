import { useEffect, useRef } from "react";
import ChatInput from "./ChatInput";
import ChatMessage from "./ChatMessage";

const EXAMPLE_PROMPTS = [
  {
    category: "GitHub MCP",
    text: "List my repositories and summarize recent open issues.",
  },
  {
    category: "Gmail MCP",
    text: "Search my latest emails related to internship or interview updates.",
  },
  {
    category: "Google Calendar MCP",
    text: "Show my upcoming meetings and summarize my schedule for this week.",
  },
  {
    category: "Cross-Platform",
    text: "Check my upcoming meetings and find any related emails.",
  },
];

export default function ChatWindow({
  messages,
  loading,
  error,
  onSendMessage,
  onConfirmWrite,
  onNewChat,
  onDismissError,
}) {
  const endRef = useRef(null);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, loading]);

  return (
    <main className="chat-main">
      <header className="chat-header">
        <div>
          <h2>AI Workspace Assistant</h2>
          <p className="chat-header-sub">
            Central Gemini reasoning across GitHub, Gmail, and Google Calendar MCP servers
          </p>
        </div>
        <button type="button" className="btn-secondary btn-sm" onClick={onNewChat}>
          New Chat
        </button>
      </header>

      {error && (
        <div className="error-banner" role="alert">
          <span>{error}</span>
          <button type="button" className="error-close" onClick={onDismissError}>
            ×
          </button>
        </div>
      )}

      <div className="messages-container">
        {messages.length === 0 ? (
          <div className="empty-state">
            <h3>Ask across your developer & productivity tools</h3>
            <p>
              Gemini decides when to call GitHub MCP, Gmail MCP, or Google Calendar MCP tools
              and synthesizes the final response.
            </p>
            <div className="example-grid">
              {EXAMPLE_PROMPTS.map((item) => (
                <button
                  key={item.text}
                  type="button"
                  className="example-card"
                  onClick={() => onSendMessage(item.text)}
                  disabled={loading}
                >
                  <span className="example-category">{item.category}</span>
                  <span className="example-text">{item.text}</span>
                </button>
              ))}
            </div>
          </div>
        ) : (
          messages.map((msg) => (
            <ChatMessage
              key={msg.id}
              message={msg}
              loading={loading}
              onConfirmWrite={onConfirmWrite}
            />
          ))
        )}

        {loading && (
          <div className="loading-indicator">
            <span className="spinner" />
            <span>Gemini is analyzing your question and coordinating MCP tools...</span>
          </div>
        )}
        <div ref={endRef} />
      </div>

      <ChatInput onSend={onSendMessage} disabled={loading} />
    </main>
  );
}
