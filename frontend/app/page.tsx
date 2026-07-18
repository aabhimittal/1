"use client";

import { useCallback, useEffect, useState } from "react";
import { api, Summary } from "@/lib/api";
import HabitCard from "@/components/HabitCard";
import NewHabitForm from "@/components/NewHabitForm";

export default function DashboardPage() {
  const [summary, setSummary] = useState<Summary | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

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

  const pct =
    summary && summary.total_habits > 0
      ? Math.round((summary.done_today / summary.total_habits) * 100)
      : 0;

  return (
    <main>
      {error && <div className="error-box">{error}</div>}

      {summary && summary.total_habits > 0 && (
        <div className="progress-banner">
          <strong>
            {summary.done_today} of {summary.total_habits} done today
          </strong>
          <span className="muted"> — {summary.date}</span>
          <div className="progress-track">
            <div className="progress-fill" style={{ width: `${pct}%` }} />
          </div>
        </div>
      )}

      <div className="habit-list">
        {summary?.habits.map((habit) => (
          <HabitCard key={habit.id} habit={habit} onToggle={handleToggle} />
        ))}
      </div>

      {summary && summary.total_habits === 0 && (
        <div className="empty-state">
          <p>No habits yet. Add your first one below 👇</p>
        </div>
      )}

      <NewHabitForm onCreated={refresh} />
    </main>
  );
}
