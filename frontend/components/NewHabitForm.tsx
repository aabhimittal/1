"use client";

import { FormEvent, useState } from "react";
import { api, browserTimezone } from "@/lib/api";
import ScheduleFields, {
  DEFAULT_SCHEDULE,
  ScheduleDraft,
  scheduleToPayload,
} from "./ScheduleFields";

const COLORS = ["#6366f1", "#22c55e", "#f59e0b", "#ef4444", "#06b6d4", "#ec4899"];

export default function NewHabitForm({ onCreated }: { onCreated: () => void }) {
  const [name, setName] = useState("");
  const [showOptions, setShowOptions] = useState(false);
  const [schedule, setSchedule] = useState<ScheduleDraft>(DEFAULT_SCHEDULE);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const incomplete =
    schedule.schedule_type === "weekdays" && schedule.weekdays.length === 0;

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    const trimmed = name.trim();
    if (!trimmed || incomplete) return;
    setSaving(true);
    setError(null);
    try {
      await api.createHabit({
        name: trimmed,
        color: COLORS[Math.floor(Math.random() * COLORS.length)],
        // Pin the habit to the browser's zone so "today" means the user's day,
        // not the server's.
        timezone: browserTimezone(),
        ...scheduleToPayload(schedule),
      });
      setName("");
      setSchedule(DEFAULT_SCHEDULE);
      setShowOptions(false);
      onCreated();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create habit.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <form className="new-habit-form" onSubmit={handleSubmit}>
      <div className="new-habit-row">
        <input
          type="text"
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="Add a habit — e.g. “Read 20 minutes”"
          maxLength={120}
          aria-label="New habit name"
        />
        <button
          type="button"
          className="ghost"
          aria-expanded={showOptions}
          onClick={() => setShowOptions((open) => !open)}
        >
          {showOptions ? "Fewer options" : "Schedule…"}
        </button>
        <button
          className="primary"
          type="submit"
          disabled={saving || !name.trim() || incomplete}
        >
          {saving ? "Adding…" : "Add"}
        </button>
      </div>

      {showOptions && (
        <div className="options-panel">
          <ScheduleFields value={schedule} onChange={setSchedule} />
          <p className="field-hint">
            Days are counted in <strong>{browserTimezone()}</strong>.
          </p>
        </div>
      )}

      {error && <div className="error-box">{error}</div>}
    </form>
  );
}
