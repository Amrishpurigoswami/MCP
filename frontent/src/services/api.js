const API_BASE = import.meta.env.VITE_API_BASE_URL || "";

async function request(path, options = {}) {
  const response = await fetch(`${API_BASE}${path}`, {
    headers: {
      "Content-Type": "application/json",
      ...(options.headers || {}),
    },
    ...options,
  });

  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(data.detail || `Request failed with status ${response.status}`);
  }
  return data;
}

export function fetchHealth() {
  return request("/api/health");
}

export function fetchMcpStatus() {
  return request("/api/mcp/status");
}

export function fetchMcpTools() {
  return request("/api/mcp/tools");
}

export function reconnectMcpServer(serverName) {
  return request(`/api/mcp/reconnect/${encodeURIComponent(serverName)}`, {
    method: "POST",
  });
}

export function sendChatMessage({
  message,
  conversationId,
  confirmationId = null,
  confirmed = null,
}) {
  const payload = {
    message,
    conversation_id: conversationId || null,
  };
  if (confirmationId !== null) {
    payload.confirmation_id = confirmationId;
    payload.confirmed = confirmed;
  }
  return request("/api/chat", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}
