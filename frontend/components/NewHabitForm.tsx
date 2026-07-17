"use client";

import { FormEvent, useState } from "react";
import { api } from "@/lib/api";

const COLORS = ["#6366f1", "#22c55e", "#f59e0b", "#ef4444", "#06b6d4", "#ec4899"];

export default function NewHabitForm({ onCreated }: { onCreated: () => void }) {
  const [name, setName] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    const trimmed = name.trim();
    if (!trimmed) return;
    setSaving(true);
    setError(null);
    try {
      const color = COLORS[Math.floor(Math.random() * COLORS.length)];
      await api.createHabit({ name: trimmed, color });
      setName("");
      onCreated();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create habit.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <form className="new-habit-form" onSubmit={handleSubmit}>
      <input
        type="text"
        value={name}
        onChange={(e) => setName(e.target.value)}
        placeholder="Add a habit — e.g. “Read 20 minutes”"
        maxLength={120}
        aria-label="New habit name"
      />
      <button className="primary" type="submit" disabled={saving || !name.trim()}>
        {saving ? "Adding…" : "Add"}
      </button>
      {error && <div className="error-box">{error}</div>}
    </form>
  );
}
