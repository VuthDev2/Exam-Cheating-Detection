import type { Metadata } from "next";
import { ResultFinalization } from "@/features/results/result-finalization";

export const metadata: Metadata = { title: "Result finalization" };

export default function AdminResultsPage() {
  return <ResultFinalization />;
}