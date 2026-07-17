import type { Metadata } from "next";
import Link from "next/link";
import "./globals.css";

export const metadata: Metadata = {
  title: "Pulse — Habit Tracker",
  description: "Track daily habits, build streaks, see your progress.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>
        <div className="container">
          <header className="topbar">
            <Link href="/" className="brand">
              Pulse<span>.</span>
            </Link>
            <span className="muted">daily habits, visible progress</span>
          </header>
          {children}
        </div>
      </body>
    </html>
  );
}
