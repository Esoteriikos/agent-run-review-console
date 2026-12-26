import type { FileChange } from "../api";
import { diffStats, lineDiff } from "../diff";

export default function FileDiff({ file }: { file: FileChange }) {
  if (file.before === null && file.after === null) {
    return (
      <div className="file">
        <div className="mono">{file.path}</div>
        <div className="muted">read only, no content change recorded</div>
      </div>
    );
  }
  const ops = lineDiff(file.before ?? "", file.after ?? "");
  const stats = diffStats(ops);
  return (
    <div className="file" data-testid="file-diff">
      <div className="row">
        <span className="mono">{file.path}</span>
        <span className="muted">
          +{stats.added} −{stats.removed}
        </span>
      </div>
      <div className="diff mono">
        {ops.map((o, i) => (
          <span key={i} className={`line ${o.op}`}>
            {o.op === "add" ? "+ " : o.op === "del" ? "- " : "  "}
            {o.text}
          </span>
        ))}
      </div>
    </div>
  );
}
