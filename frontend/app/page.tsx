"use client";

import { useCallback, useEffect, useState } from "react";
import { api, Summary } from "@/lib/api";
import HabitCard from "@/components/HabitCard";
import NewHabitForm from "@/components/NewHabitForm";

export default function DashboardPage() {
  const [summary, setSummary] = useState<Summary | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [dueOnly, setDueOnly] = useState(false);

  const refresh = useCallback(async () => {
    try {
      setSummary(await api.getSummary());
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load habits.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  const handleToggle = async (id: number) => {
    // Optimistic update, then re-sync with the server.
    setSummary((prev) => {
      if (!prev) return prev;
      const habits = prev.habits.map((h) =>
        h.id === id ? { ...h, checked_today: !h.checked_today } : h
      );
      return {
        ...prev,
        habits,
        done_today: habits.filter((h) => h.checked_today).length,
      };
    });
    try {
      await api.toggleCheckIn(id);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to save check-in.");
    }
    refresh();
  };

  if (loading) return <p className="muted">Loading…</p>;

  // Progress is measured against the habits actually due today, so a rest day
  // doesn't count against the user.
  const denominator = summary?.due_today ?? 0;
  const pct =
    summary && denominator > 0
      ? Math.round((summary.done_today / denominator) * 100)
      : 0;

  const visible = summary
    ? summary.habits.filter((h) => !dueOnly || h.due_today)
    : [];

  return (
    <main>
      {error && <div className="error-box">{error}</div>}

      {summary && summary.total_habits > 0 && (
        <div className="progress-banner">
          <div className="banner-head">
            <strong>
              {summary.done_today} of {denominator} due today
            </strong>
            <span className="muted">{summary.date}</span>
          </div>
          <div className="progress-track">
            <div className="progress-fill" style={{ width: `${pct}%` }} />
          </div>
          <div className="banner-foot">
            {summary.at_risk > 0 ? (
              <span className="risk-note">
                ⚠ {summary.at_risk} {summary.at_risk === 1 ? "streak" : "streaks"} at
                risk today
              </span>
            ) : (
              <span className="muted">Nothing at risk right now.</span>
            )}
            {summary.total_habits > denominator && (
              <label className="toggle-filter">
                <input
                  type="checkbox"
                  checked={dueOnly}
                  onChange={(e) => setDueOnly(e.target.checked)}
                />
                Only show what&rsquo;s due
              </label>
            )}
          </div>
        </div>
      )}

      <div className="habit-list">
        {visible.map((habit) => (
          <HabitCard key={habit.id} habit={habit} onToggle={handleToggle} />
        ))}
      </div>

      {summary && summary.total_habits === 0 && (
        <div className="empty-state">
          <p>No habits yet. Add your first one below 👇</p>
        </div>
      )}

      {summary && summary.total_habits > 0 && visible.length === 0 && (
        <div className="empty-state">
          <p>Nothing due today — enjoy the rest day.</p>
        </div>
      )}

      <NewHabitForm onCreated={refresh} />
    </main>
  );
}
