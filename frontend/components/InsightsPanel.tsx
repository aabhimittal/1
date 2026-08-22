"use client";

import { HabitInsights } from "@/lib/api";

const TREND_ICON = { rising: "↗", falling: "↘", steady: "→" } as const;

function pct(value: number) {
  return `${Math.round(value * 100)}%`;
}

export default function InsightsPanel({ insights }: { insights: HabitInsights }) {
  const { weekday_breakdown, best_weekday, worst_weekday } = insights;
  const hasHistory = weekday_breakdown.some((row) => row.due > 0);

  return (
    <section className="insights">
      <div className="insights-head">
        <h2>Insights</h2>
        <span className={`trend ${insights.trend}`}>
          {TREND_ICON[insights.trend]} {insights.trend}
          <span className="muted">
            {" "}
            {pct(insights.completion_rate)} vs {pct(insights.previous_rate)} in the
            previous {insights.window_days} days
          </span>
        </span>
      </div>

      {insights.at_risk && (
        <p className="risk-note" role="status">
          ⚠ {insights.risk_reason}
        </p>
      )}

      {hasHistory ? (
        <>
          <div className="weekday-bars">
            {weekday_breakdown.map((row) => (
              <div key={row.weekday} className="weekday-bar">
                <div className="bar-track" title={`${row.completed} of ${row.due} due`}>
                  <div
                    className="bar-fill"
                    style={{ height: `${Math.round(row.rate * 100)}%` }}
                  />
                </div>
                <span className="bar-label">{row.label.slice(0, 3)}</span>
                <span className="bar-value">{row.due ? pct(row.rate) : "—"}</span>
              </div>
            ))}
          </div>
          <p className="muted">
            {best_weekday && `Strongest on ${best_weekday.label}`}
            {best_weekday && worst_weekday && best_weekday.weekday !== worst_weekday.weekday
              ? `, weakest on ${worst_weekday.label}.`
              : "."}
          </p>
        </>
      ) : (
        <p className="muted">
          Not enough history yet — check in a few times and patterns will show up here.
        </p>
      )}
    </section>
  );
}
