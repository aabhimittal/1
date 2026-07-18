import { DayCell } from "@/lib/api";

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
          className={`week-dot${day.checked ? " on" : ""}`}
          style={day.checked && color ? { background: color } : undefined}
          title={`${day.date}: ${day.checked ? "done" : "missed"}`}
        />
      ))}
    </div>
  );
}
