"use client";

import Link from "next/link";
import { SummaryHabit } from "@/lib/api";
import WeekStrip from "./WeekStrip";

interface Props {
  habit: SummaryHabit;
  onToggle: (id: number) => void;
}

export default function HabitCard({ habit, onToggle }: Props) {
  return (
    <div className="habit-card">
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
          {habit.current_streak > 0
            ? `🔥 ${habit.current_streak}-day streak`
            : "No streak yet"}
        </div>
      </div>
      <WeekStrip week={habit.week} color={habit.color} />
    </div>
  );
}
