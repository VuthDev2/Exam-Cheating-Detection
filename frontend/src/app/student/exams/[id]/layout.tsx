import { StudentExamMonitoringProvider } from "@/features/exam-sessions/student-monitoring-context";

export default async function StudentExamLayout({
  children,
  params,
}: {
  children: React.ReactNode;
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  return (
    <StudentExamMonitoringProvider sessionId={id}>
      {children}
    </StudentExamMonitoringProvider>
  );
}
