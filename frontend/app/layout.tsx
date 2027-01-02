import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Division 08 Takeoff",
  description: "PDF-to-takeoff demonstration powered by the existing Airflow, Snowflake and dbt pipeline",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
