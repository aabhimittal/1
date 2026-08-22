import { DayCell } from "@/lib/api";

function describe(day: DayCell) {
  if (day.checked) return "done";
  return day.due ? "missed" : "not scheduled";
}

export default function WeekStrip({
  week,
  color,
}: {
  week: DayCell[];
  color?: string;
}) {
  return (
    <div className="week-strip" aria-label="Last 7 days">
      {week.map((day) => (
        <span
          key={day.date}
          // Days the habit was never scheduled for are dimmed rather than shown
          // as failures — a Mon/Wed/Fri habit hasn't "missed" every Tuesday.
          className={[
            "week-dot",
            day.checked ? "on" : "",
            day.due ? "" : "off-schedule",
          ].join(" ")}
          style={day.checked && color ? { background: color } : undefined}
          title={`${day.date}: ${describe(day)}`}
        />
      ))}
    </div>
  );
}
