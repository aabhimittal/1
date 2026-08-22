"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { api, Habit, HabitInsights, HabitStats } from "@/lib/api";
import Heatmap from "@/components/Heatmap";
import InsightsPanel from "@/components/InsightsPanel";

function streakUnitLabel(stats: HabitStats) {
  const unit = stats.streak_unit === "weeks" ? "week" : "day";
  return `Current streak (${unit}s)`;
}

export default function HabitDetailPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const id = Number(params.id);

  const [habit, setHabit] = useState<Habit | null>(null);
  const [stats, setStats] = useState<HabitStats | null>(null);
  const [insights, setInsights] = useState<HabitInsights | null>(null);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    try {
      const [h, s, i] = await Promise.all([
        api.getHabit(id),
        api.getStats(id),
        api.getInsights(id),
      ]);
      setHabit(h);
      setStats(s);
      setInsights(i);
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load habit.");
    }
  }, [id]);

  useEffect(() => {
    if (Number.isFinite(id)) refresh();
  }, [id, refresh]);

  const handleToggleToday = async () => {
    try {
      await api.toggleCheckIn(id);
      refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to save check-in.");
    }
  };

  const handleDelete = async () => {
    if (!window.confirm(`Delete “${habit?.name}” and all its history?`)) return;
    try {
      await api.deleteHabit(id);
      router.push("/");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to delete habit.");
    }
  };

  if (error) {
    return (
      <main>
        <Link href="/" className="back-link">← Back to dashboard</Link>
        <div className="error-box" style={{ marginTop: "1rem" }}>{error}</div>
      </main>
    );
  }

  if (!habit || !stats) return <p className="muted">Loading…</p>;

  return (
    <main>
      <Link href="/" className="back-link">← Back to dashboard</Link>

      <div className="detail-header">
        <div>
          <h1>
            {habit.emoji && <span>{habit.emoji} </span>}
            {habit.name}
          </h1>
          <div className="badge-row">
            <span className="badge">{stats.schedule_label}</span>
            <span className="badge" title="Days are counted in this time zone">
              🌍 {stats.timezone}
            </span>
            {!habit.due_today && <span className="badge">Rest day</span>}
            {stats.streak_protected && (
              <span className="badge frozen">
                ❄ Held by {stats.freezes_used}{" "}
                {stats.freezes_used === 1 ? "freeze" : "freezes"}
              </span>
            )}
          </div>
        </div>
        <button
          className={`check-btn${habit.checked_today ? " checked" : ""}`}
          onClick={handleToggleToday}
          aria-label={habit.checked_today ? "Uncheck today" : "Check off today"}
        >
          ✓
        </button>
      </div>
      {habit.description && <p className="muted">{habit.description}</p>}

      <div className="stats-grid">
        <div className="stat-tile">
          <div className="stat-value">🔥 {stats.current_streak}</div>
          <div className="stat-label">{streakUnitLabel(stats)}</div>
        </div>
        <div className="stat-tile">
          <div className="stat-value">{stats.longest_streak}</div>
          <div className="stat-label">Longest streak</div>
        </div>
        <div className="stat-tile">
          <div className="stat-value">{stats.total_checkins}</div>
          <div className="stat-label">Total check-ins</div>
        </div>
        <div className="stat-tile">
          <div className="stat-value">
            {Math.round(stats.completion_rate_30d * 100)}%
          </div>
          <div className="stat-label">Last 30 days on schedule</div>
        </div>
      </div>

      {insights && <InsightsPanel insights={insights} />}

      <h2 style={{ fontSize: "1rem", marginTop: "1.5rem" }}>Last 13 weeks</h2>
      <Heatmap history={stats.history} color={habit.color} />
      {stats.history.some((day) => !day.due) && (
        <p className="muted">
          Outlined squares are days this habit wasn&rsquo;t scheduled for.
        </p>
      )}

      <div style={{ marginTop: "2rem" }}>
        <button className="danger" onClick={handleDelete}>
          Delete habit
        </button>
      </div>
    </main>
  );
}
