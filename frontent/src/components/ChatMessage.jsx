import ToolActivity from "./ToolActivity";

export default function ChatMessage({ message, onConfirmWrite, loading }) {
  const isUser = message.role === "user";
  const pending = message.pendingConfirmation;

  return (
    <div className={`message-row ${isUser ? "message-user" : "message-assistant"}`}>
      <div className="message-avatar">{isUser ? "You" : "AI"}</div>
      <div className="message-bubble">
        <div className="message-role">
          {isUser ? "You" : "Gemini Assistant"}
        </div>

        {message.toolActivities && message.toolActivities.length > 0 && (
          <ToolActivity activities={message.toolActivities} />
        )}

        <div className="message-text">{message.content}</div>

        {pending && !pending.resolved && (
          <div className="confirmation-card">
            <div className="confirmation-title">Confirmation Required</div>
            <p className="confirmation-reason">{pending.reason}</p>
            <div className="confirmation-meta">
              <span>Server: {pending.server_display_name}</span>
              <span>Tool: <code>{pending.tool_name}</code></span>
            </div>
            {pending.arguments && Object.keys(pending.arguments).length > 0 && (
              <pre className="confirmation-args">
                {JSON.stringify(pending.arguments, null, 2)}
              </pre>
            )}
            <div className="confirmation-actions">
              <button
                type="button"
                className="btn-primary btn-sm"
                disabled={loading}
                onClick={() => onConfirmWrite(message.id, pending.confirmation_id, true)}
              >
                Approve & Execute
              </button>
              <button
                type="button"
                className="btn-danger btn-sm"
                disabled={loading}
                onClick={() => onConfirmWrite(message.id, pending.confirmation_id, false)}
              >
                Cancel
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
