// Typed client for the Pulse Django API. All calls go through the Next.js
// rewrite (/api/*), which proxies to the backend server-side.

export type ScheduleType = "daily" | "weekdays" | "interval" | "weekly_target";
export type StreakUnit = "days" | "weeks";
export type Trend = "rising" | "falling" | "steady";

export interface Habit {
  id: number;
  name: string;
  description: string;
  emoji: string;
  color: string;
  archived: boolean;
  created_at: string;
  timezone: string;
  schedule_type: ScheduleType;
  weekdays: number[];
  interval_days: number;
  weekly_target: number;
  freeze_budget: number;
  start_date: string | null;
  schedule_label: string;
  current_streak: number;
  streak_unit: StreakUnit;
  streak_protected: boolean;
  freezes_used: number;
  checked_today: boolean;
  due_today: boolean;
  today: string;
}

export interface DayCell {
  date: string;
  checked: boolean;
  /** False on days this habit was never scheduled for. */
  due: boolean;
}

export interface HabitStats {
  current_streak: number;
  longest_streak: number;
  streak_unit: StreakUnit;
  streak_protected: boolean;
  freezes_used: number;
  total_checkins: number;
  completion_rate_30d: number;
  schedule_label: string;
  timezone: string;
  today: string;
  history: DayCell[];
}

export interface WeekdayStat {
  weekday: number;
  label: string;
  due: number;
  completed: number;
  rate: number;
}

export interface HabitInsights {
  habit_id: number;
  name: string;
  schedule_label: string;
  window_days: number;
  completion_rate: number;
  previous_rate: number;
  momentum: number;
  trend: Trend;
  best_weekday: WeekdayStat | null;
  worst_weekday: WeekdayStat | null;
  weekday_breakdown: WeekdayStat[];
  at_risk: boolean;
  risk_reason: string;
}

export interface SummaryHabit {
  id: number;
  name: string;
  emoji: string;
  color: string;
  today: string;
  timezone: string;
  checked_today: boolean;
  due_today: boolean;
  current_streak: number;
  streak_unit: StreakUnit;
  streak_protected: boolean;
  schedule_label: string;
  at_risk: boolean;
  risk_reason: string;
  week: DayCell[];
}

export interface Summary {
  date: string;
  timezone: string;
  total_habits: number;
  due_today: number;
  done_today: number;
  at_risk: number;
  habits: SummaryHabit[];
}

/** The browser's IANA zone, so a habit's day boundary matches the user's. */
export function browserTimezone(): string {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
  } catch {
    return "UTC";
  }
}

function newIdempotencyKey(): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) {
    return crypto.randomUUID();
  }
  return `${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`/api${path}`, {
    headers: { "Content-Type": "application/json" },
    cache: "no-store",
    ...init,
  });
  if (!res.ok) {
    const body = await res.text().catch(() => "");
    throw new Error(`API ${res.status}: ${body || res.statusText}`);
  }
  if (res.status === 204) return undefined as T;
  return res.json();
}

/**
 * Retry a write once, reusing the same idempotency key.
 *
 * A dropped connection looks identical whether the request never arrived or
 * the response was lost on the way back. Retrying blindly would flip a toggle
 * a second time; retrying under the same key lets the server replay the
 * original outcome instead of repeating the write.
 */
async function idempotentWrite<T>(path: string, body: unknown): Promise<T> {
  const key = newIdempotencyKey();
  const init: RequestInit = {
    method: "POST",
    body: JSON.stringify(body),
    headers: { "Content-Type": "application/json", "Idempotency-Key": key },
  };
  try {
    return await request<T>(path, init);
  } catch (err) {
    // Only a transport failure is safe to retry; a 4xx will fail identically.
    if (err instanceof TypeError) return request<T>(path, init);
    throw err;
  }
}

export interface SyncOperation {
  habit: number;
  date?: string;
  action?: "check" | "uncheck" | "toggle";
}

export interface SyncResult {
  applied: number;
  failed: number;
  results: Array<{
    index: number;
    habit?: number;
    status: "ok" | "error";
    date?: string;
    checked?: boolean;
    detail?: string;
  }>;
}

export const api = {
  getSummary: (tz = browserTimezone()) =>
    request<Summary>(`/summary/?tz=${encodeURIComponent(tz)}`),

  listHabits: () =>
    request<{ count: number; results: Habit[] }>("/habits/").then((r) => r.results),

  getHabit: (id: number) => request<Habit>(`/habits/${id}/`),

  createHabit: (data: Partial<Habit>) =>
    request<Habit>("/habits/", { method: "POST", body: JSON.stringify(data) }),

  updateHabit: (id: number, data: Partial<Habit>) =>
    request<Habit>(`/habits/${id}/`, { method: "PATCH", body: JSON.stringify(data) }),

  deleteHabit: (id: number) => request<void>(`/habits/${id}/`, { method: "DELETE" }),

  toggleCheckIn: (id: number, date?: string) =>
    idempotentWrite<{ date: string; checked: boolean }>(
      `/habits/${id}/toggle/`,
      date ? { date } : {}
    ),

  getStats: (id: number, days = 91) =>
    request<HabitStats>(`/habits/${id}/stats/?days=${days}`),

  getInsights: (id: number, window = 30) =>
    request<HabitInsights>(`/habits/${id}/insights/?window=${window}`),

  getInsightsFeed: (window = 30) =>
    request<{
      window_days: number;
      habit_count: number;
      average_completion: number;
      at_risk: Array<{ habit_id: number; name: string; reason: string }>;
      rising: string[];
      falling: string[];
      habits: HabitInsights[];
    }>(`/insights/?window=${window}`),

  sync: (operations: SyncOperation[]) =>
    idempotentWrite<SyncResult>("/sync/", { operations }),
};
