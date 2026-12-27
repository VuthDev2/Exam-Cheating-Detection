import type { Metadata } from "next";
import { ManualGrading } from "@/features/grading/manual-grading";

export const metadata: Metadata = { title: "Manual grading" };

export default async function ManualGradingPage({
  params,
}: {
  params: Promise<{ attemptId: string }>;
}) {
  const { attemptId } = await params;
  return <ManualGrading attemptId={attemptId} />;
}