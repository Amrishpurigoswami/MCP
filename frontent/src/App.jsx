import { useCallback, useEffect, useState } from "react";
import ChatWindow from "./components/ChatWindow";
import ConnectionStatus from "./components/ConnectionStatus";
import {
  fetchHealth,
  fetchMcpStatus,
  fetchMcpTools,
  reconnectMcpServer,
  sendChatMessage,
} from "./services/api";

export default function App() {
  const [health, setHealth] = useState(null);
  const [mcpStatus, setMcpStatus] = useState(null);
  const [mcpTools, setMcpTools] = useState(null);
  const [reconnectingServer, setReconnectingServer] = useState(null);

  const [conversationId, setConversationId] = useState(null);
  const [messages, setMessages] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  const loadSystemStatus = useCallback(async () => {
    try {
      const [h, s, t] = await Promise.all([
        fetchHealth(),
        fetchMcpStatus(),
        fetchMcpTools(),
      ]);
      setHealth(h);
      setMcpStatus(s);
      setMcpTools(t);
    } catch (err) {
      setHealth(null);
      setError(`Backend unavailable: ${err.message}`);
    }
  }, []);

  useEffect(() => {
    loadSystemStatus();
  }, [loadSystemStatus]);

  async function handleReconnect(serverName) {
    setReconnectingServer(serverName);
    setError(null);
    try {
      await reconnectMcpServer(serverName);
      await loadSystemStatus();
    } catch (err) {
      setError(`Failed to reconnect ${serverName}: ${err.message}`);
    } finally {
      setReconnectingServer(null);
    }
  }

  async function handleSendMessage(text) {
    setError(null);
    const userMsg = {
      id: `user-${Date.now()}`,
      role: "user",
      content: text,
    };
    setMessages((prev) => [...prev, userMsg]);
    setLoading(true);

    try {
      const data = await sendChatMessage({
        message: text,
        conversationId,
      });
      setConversationId(data.conversation_id);
      const assistantMsg = {
        id: `assistant-${Date.now()}`,
        role: "assistant",
        content: data.response,
        toolActivities: data.tool_activities || [],
        pendingConfirmation: data.pending_confirmation
          ? { ...data.pending_confirmation, resolved: false }
          : null,
      };
      setMessages((prev) => [...prev, assistantMsg]);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  async function handleConfirmWrite(messageId, confirmationId, confirmed) {
    setError(null);
    setLoading(true);

    setMessages((prev) =>
      prev.map((m) =>
        m.id === messageId && m.pendingConfirmation
          ? {
              ...m,
              pendingConfirmation: { ...m.pendingConfirmation, resolved: true },
            }
          : m
      )
    );

    try {
      const data = await sendChatMessage({
        message: confirmed ? "Approve" : "Cancel",
        conversationId,
        confirmationId,
        confirmed,
      });
      setConversationId(data.conversation_id);
      const assistantMsg = {
        id: `assistant-${Date.now()}`,
        role: "assistant",
        content: data.response,
        toolActivities: data.tool_activities || [],
        pendingConfirmation: data.pending_confirmation
          ? { ...data.pending_confirmation, resolved: false }
          : null,
      };
      setMessages((prev) => [...prev, assistantMsg]);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  function handleNewChat() {
    setConversationId(null);
    setMessages([]);
    setError(null);
  }

  return (
    <div className="app-shell">
      <ConnectionStatus
        health={health}
        mcpStatus={mcpStatus}
        mcpTools={mcpTools}
        reconnectingServer={reconnectingServer}
        onReconnect={handleReconnect}
        onRefresh={loadSystemStatus}
      />
      <ChatWindow
        messages={messages}
        loading={loading}
        error={error}
        onSendMessage={handleSendMessage}
        onConfirmWrite={handleConfirmWrite}
        onNewChat={handleNewChat}
        onDismissError={() => setError(null)}
      />
    </div>
  );
}
