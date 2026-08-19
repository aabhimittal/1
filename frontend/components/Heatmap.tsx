import { DayCell } from "@/lib/api";

function describe(day: DayCell) {
  if (day.checked) return "done";
  return day.due ? "missed" : "not scheduled";
}

/** GitHub-style contribution heatmap: columns are weeks, rows are weekdays. */
export default function Heatmap({
  history,
  color,
}: {
  history: DayCell[];
  color?: string;
}) {
  if (history.length === 0) return null;

  // Pad the start so the first column begins on a Sunday.
  const firstDay = new Date(`${history[0].date}T00:00:00`).getDay();
  const padded: (DayCell | null)[] = [
    ...Array.from({ length: firstDay }, () => null),
    ...history,
  ];

  return (
    <div className="heatmap" role="img" aria-label="Check-in history heatmap">
      {padded.map((cell, i) =>
        cell ? (
          <span
            key={cell.date}
            className={[
              "heatmap-cell",
              cell.checked ? "on" : "",
              cell.due ? "" : "off-schedule",
            ].join(" ")}
            style={cell.checked && color ? { background: color } : undefined}
            title={`${cell.date}: ${describe(cell)}`}
          />
        ) : (
          <span key={`pad-${i}`} className="heatmap-cell" style={{ opacity: 0 }} />
        )
      )}
    </div>
  );
}
