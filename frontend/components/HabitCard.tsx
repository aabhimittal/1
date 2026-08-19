"use client";

import Link from "next/link";
import { SummaryHabit } from "@/lib/api";
import WeekStrip from "./WeekStrip";

interface Props {
  habit: SummaryHabit;
  onToggle: (id: number) => void;
}

function streakLabel(habit: SummaryHabit) {
  if (habit.current_streak === 0) return "No streak yet";
  // "4-week streak", not "4-weeks streak" — the unit stays singular when it is
  // hyphenated onto the count.
  const unit = habit.streak_unit === "weeks" ? "week" : "day";
  return `🔥 ${habit.current_streak}-${unit} streak`;
}

export default function HabitCard({ habit, onToggle }: Props) {
  return (
    <div className={`habit-card${habit.due_today ? "" : " off-duty"}`}>
      <button
        className={`check-btn${habit.checked_today ? " checked" : ""}`}
        onClick={() => onToggle(habit.id)}
        aria-label={habit.checked_today ? "Uncheck today" : "Check off today"}
        title={habit.checked_today ? "Done today — click to undo" : "Mark done today"}
      >
        ✓
      </button>
      <div className="habit-meta">
        <Link href={`/habits/${habit.id}`}>
          <div className="habit-name">
            {habit.emoji && <span>{habit.emoji} </span>}
            {habit.name}
          </div>
        </Link>
        <div className="streak">
          {streakLabel(habit)}
          <span className="badge-row">
            <span className="badge">{habit.schedule_label}</span>
            {!habit.due_today && <span className="badge">Rest day</span>}
            {habit.streak_protected && (
              <span className="badge frozen" title="A freeze is holding this streak">
                ❄ Frozen
              </span>
            )}
            {habit.at_risk && (
              <span className="badge risk" title={habit.risk_reason}>
                At risk
              </span>
            )}
          </span>
        </div>
      </div>
      <WeekStrip week={habit.week} color={habit.color} />
    </div>
  );
}
