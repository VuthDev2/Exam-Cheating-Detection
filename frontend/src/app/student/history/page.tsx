import type { Metadata } from "next";
import { StudentHistory } from "@/features/history/student-history";

export const metadata: Metadata = { title: "History" };

export default function StudentHistoryPage() {
  return <StudentHistory />;
}