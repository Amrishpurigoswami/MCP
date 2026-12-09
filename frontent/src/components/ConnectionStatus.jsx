import { useState } from "react";

const STATUS_LABELS = {
  connected: "Connected",
  disconnected: "Disconnected",
  error: "Attention Needed",
  disabled: "Disabled",
  connecting: "Connecting...",
};

export default function ConnectionStatus({
  health,
  mcpStatus,
  mcpTools,
  reconnectingServer,
  onReconnect,
  onRefresh,
}) {
  const [showTools, setShowTools] = useState(false);
  const servers = mcpStatus?.servers || [];
  const toolsByServer = mcpTools?.tools_by_server || {};

  return (
    <aside className="sidebar">
      <div className="sidebar-header">
        <div className="brand">
          <div className="brand-dot" />
          <div>
            <h1>Multi-MCP Assistant</h1>
            <p className="subtitle">Gemini + Traditional MCP Host</p>
          </div>
        </div>
        <button
          type="button"
          className="btn-secondary btn-sm"
          onClick={onRefresh}
          title="Refresh backend and MCP status"
        >
          Refresh
        </button>
      </div>

      <div className="panel-card">
        <div className="panel-row">
          <span className="label">Backend API</span>
          <span className={`pill ${health ? "pill-ok" : "pill-err"}`}>
            {health ? "Online" : "Offline"}
          </span>
        </div>
        <div className="panel-row">
          <span className="label">Gemini Engine</span>
          <span className={`pill ${health?.gemini_configured ? "pill-ok" : "pill-warn"}`}>
            {health?.gemini_configured ? "Configured" : "Missing Key"}
          </span>
        </div>
        <div className="panel-row">
          <span className="label">Discovered Tools</span>
          <span className="metric">{mcpStatus?.total_tools ?? 0}</span>
        </div>
      </div>

      <div className="section-title">MCP Servers</div>
      <div className="server-list">
        {servers.map((server) => (
          <div key={server.name} className={`server-card server-${server.name}`}>
            <div className="server-top">
              <div className="server-name-wrap">
                <span className={`status-dot status-${server.status}`} />
                <span className="server-name">{server.display_name}</span>
              </div>
              <span className="transport-badge">{server.transport}</span>
            </div>

            <div className="server-meta">
              <span>{STATUS_LABELS[server.status] || server.status}</span>
              <span>
                {server.tool_count} tool{server.tool_count === 1 ? "" : "s"}
                {server.read_only ? " · Read-Only" : " · Read/Write"}
              </span>
            </div>

            {server.last_error && (
              <p className="server-error" title={server.last_error}>
                {server.last_error}
              </p>
            )}

            {server.enabled && (
              <button
                type="button"
                className="btn-secondary btn-xs reconnect-btn"
                disabled={reconnectingServer === server.name}
                onClick={() => onReconnect(server.name)}
              >
                {reconnectingServer === server.name ? "Reconnecting..." : "Reconnect"}
              </button>
            )}
          </div>
        ))}
      </div>

      <button
        type="button"
        className="btn-secondary tools-toggle"
        onClick={() => setShowTools((prev) => !prev)}
      >
        {showTools ? "Hide Discovered Tools" : `View Discovered Tools (${mcpTools?.total_tools ?? 0})`}
      </button>

      {showTools && (
        <div className="tools-drawer">
          {Object.keys(toolsByServer).length === 0 ? (
            <p className="muted">No tools discovered yet. Configure credentials in backend/.env.</p>
          ) : (
            Object.entries(toolsByServer).map(([serverName, tools]) => (
              <div key={serverName} className="tools-group">
                <div className="tools-group-title">
                  {serverName.toUpperCase()} ({tools.length})
                </div>
                {tools.map((tool) => (
                  <div key={tool.gemini_name} className="tool-chip">
                    <div className="tool-chip-name">{tool.original_name}</div>
                    {tool.description && (
                      <div className="tool-chip-desc">{tool.description}</div>
                    )}
                  </div>
                ))}
              </div>
            ))
          )}
        </div>
      )}
    </aside>
  );
}
