import { useState } from "react";

export default function ToolActivity({ activities }) {
  const [expanded, setExpanded] = useState(false);

  if (!activities || activities.length === 0) {
    return null;
  }

  return (
    <div className="tool-activity-box">
      <button
        type="button"
        className="tool-activity-header"
        onClick={() => setExpanded((prev) => !prev)}
      >
        <span>
          MCP Tool Activity ({activities.length} step{activities.length === 1 ? "" : "s"})
        </span>
        <span className="tool-activity-toggle">{expanded ? "Hide" : "Details"}</span>
      </button>

      <div className="tool-activity-list">
        {activities.map((item) => (
          <div key={`${item.step}-${item.tool_name}`} className={`activity-row activity-${item.status}`}>
            <div className="activity-main">
              <span className={`server-pill server-pill-${item.server_name}`}>
                {item.server_display_name}
              </span>
              <code className="activity-tool">{item.tool_name}</code>
              <span className={`activity-status status-badge-${item.status}`}>{item.status}</span>
              {item.duration_ms != null && (
                <span className="activity-duration">{item.duration_ms} ms</span>
              )}
            </div>
            {expanded && (
              <div className="activity-details">
                {item.summary && <div className="activity-summary">{item.summary}</div>}
                {item.error && <div className="activity-error">Error: {item.error}</div>}
                {item.arguments && Object.keys(item.arguments).length > 0 && (
                  <pre className="activity-args">
                    {JSON.stringify(item.arguments, null, 2)}
                  </pre>
                )}
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}
