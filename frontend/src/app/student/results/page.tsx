import type { Metadata } from "next";
import { StudentResults } from "@/features/results/student-results";

export const metadata: Metadata = { title: "My results" };

export default function StudentResultsPage() {
  return <StudentResults />;
}