import type { Metadata } from "next";
import { SupervisorHistory } from "@/features/reviews/supervisor-history";

export const metadata: Metadata = { title: "Review history" };

export default function SupervisorHistoryPage() {
  return <SupervisorHistory />;
}