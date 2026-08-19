"use client";

import { ScheduleType } from "@/lib/api";

const WEEKDAY_LABELS = ["M", "T", "W", "T", "F", "S", "S"];
const WEEKDAY_NAMES = [
  "Monday",
  "Tuesday",
  "Wednesday",
  "Thursday",
  "Friday",
  "Saturday",
  "Sunday",
];

export interface ScheduleDraft {
  schedule_type: ScheduleType;
  weekdays: number[];
  interval_days: number;
  weekly_target: number;
  freeze_budget: number;
}

export const DEFAULT_SCHEDULE: ScheduleDraft = {
  schedule_type: "daily",
  weekdays: [0, 1, 2, 3, 4, 5, 6],
  interval_days: 2,
  weekly_target: 3,
  freeze_budget: 0,
};

/** Only the fields the chosen schedule kind actually uses. */
export function scheduleToPayload(draft: ScheduleDraft) {
  const base = {
    schedule_type: draft.schedule_type,
    freeze_budget: draft.freeze_budget,
  };
  if (draft.schedule_type === "weekdays") {
    return { ...base, weekdays: draft.weekdays };
  }
  if (draft.schedule_type === "interval") {
    return { ...base, interval_days: draft.interval_days };
  }
  if (draft.schedule_type === "weekly_target") {
    return { ...base, weekly_target: draft.weekly_target };
  }
  return base;
}

interface Props {
  value: ScheduleDraft;
  onChange: (next: ScheduleDraft) => void;
}

export default function ScheduleFields({ value, onChange }: Props) {
  const set = (patch: Partial<ScheduleDraft>) => onChange({ ...value, ...patch });

  const toggleWeekday = (day: number) => {
    const next = value.weekdays.includes(day)
      ? value.weekdays.filter((d) => d !== day)
      : [...value.weekdays, day].sort((a, b) => a - b);
    set({ weekdays: next });
  };

  return (
    <div className="schedule-fields">
      <label className="field">
        <span className="field-label">Repeats</span>
        <select
          value={value.schedule_type}
          onChange={(e) => set({ schedule_type: e.target.value as ScheduleType })}
        >
          <option value="daily">Every day</option>
          <option value="weekdays">Specific weekdays</option>
          <option value="interval">Every N days</option>
          <option value="weekly_target">N times per week</option>
        </select>
      </label>

      {value.schedule_type === "weekdays" && (
        <div className="field">
          <span className="field-label">On these days</span>
          <div className="weekday-picker" role="group" aria-label="Weekdays">
            {WEEKDAY_LABELS.map((label, day) => (
              <button
                key={day}
                type="button"
                className={`weekday-chip${value.weekdays.includes(day) ? " on" : ""}`}
                aria-pressed={value.weekdays.includes(day)}
                aria-label={WEEKDAY_NAMES[day]}
                onClick={() => toggleWeekday(day)}
              >
                {label}
              </button>
            ))}
          </div>
          {value.weekdays.length === 0 && (
            <span className="field-hint warn">Pick at least one day.</span>
          )}
        </div>
      )}

      {value.schedule_type === "interval" && (
        <label className="field">
          <span className="field-label">Every</span>
          <div className="inline-field">
            <input
              type="number"
              min={1}
              max={365}
              value={value.interval_days}
              onChange={(e) => set({ interval_days: Number(e.target.value) })}
            />
            <span className="muted">days</span>
          </div>
        </label>
      )}

      {value.schedule_type === "weekly_target" && (
        <label className="field">
          <span className="field-label">Target</span>
          <div className="inline-field">
            <input
              type="number"
              min={1}
              max={7}
              value={value.weekly_target}
              onChange={(e) => set({ weekly_target: Number(e.target.value) })}
            />
            <span className="muted">times per week</span>
          </div>
          <span className="field-hint">
            Streaks count weeks — pick any days you like.
          </span>
        </label>
      )}

      <label className="field">
        <span className="field-label">Streak freezes</span>
        <div className="inline-field">
          <input
            type="number"
            min={0}
            max={31}
            value={value.freeze_budget}
            onChange={(e) => set({ freeze_budget: Number(e.target.value) })}
          />
          <span className="muted">per month</span>
        </div>
        <span className="field-hint">
          Each freeze absorbs one missed day so the streak survives.
        </span>
      </label>
    </div>
  );
}
