// Typed client for the Pulse Django API. All calls go through the Next.js
// rewrite (/api/*), which proxies to the backend server-side.

export interface Habit {
  id: number;
  name: string;
  description: string;
  emoji: string;
  color: string;
  archived: boolean;
  created_at: string;
  current_streak: number;
  checked_today: boolean;
}

export interface DayCell {
  date: string;
  checked: boolean;
}

export interface HabitStats {
  current_streak: number;
  longest_streak: number;
  total_checkins: number;
  completion_rate_30d: number;
  history: DayCell[];
}

export interface SummaryHabit {
  id: number;
  name: string;
  emoji: string;
  color: string;
  checked_today: boolean;
  current_streak: number;
  week: DayCell[];
}

export interface Summary {
  date: string;
  total_habits: number;
  done_today: number;
  habits: SummaryHabit[];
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

export const api = {
  getSummary: () => request<Summary>("/summary/"),

  listHabits: () =>
    request<{ count: number; results: Habit[] }>("/habits/").then((r) => r.results),

  getHabit: (id: number) => request<Habit>(`/habits/${id}/`),

  createHabit: (data: Partial<Habit>) =>
    request<Habit>("/habits/", { method: "POST", body: JSON.stringify(data) }),

  updateHabit: (id: number, data: Partial<Habit>) =>
    request<Habit>(`/habits/${id}/`, { method: "PATCH", body: JSON.stringify(data) }),

  deleteHabit: (id: number) =>
    request<void>(`/habits/${id}/`, { method: "DELETE" }),

  toggleCheckIn: (id: number, date?: string) =>
    request<{ date: string; checked: boolean }>(`/habits/${id}/toggle/`, {
      method: "POST",
      body: JSON.stringify(date ? { date } : {}),
    }),

  getStats: (id: number, days = 91) =>
    request<HabitStats>(`/habits/${id}/stats/?days=${days}`),
};
