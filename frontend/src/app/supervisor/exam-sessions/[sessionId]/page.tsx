import { redirect } from "next/navigation";

export default async function SupervisorExamSessionDetailAliasPage({
  params,
  searchParams,
}: {
  params: Promise<{ sessionId: string }>;
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const { sessionId } = await params;
  const query = await searchParams;
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (typeof value === "string") search.set(key, value);
    else if (Array.isArray(value)) {
      for (const item of value) search.append(key, item);
    }
  }
  const suffix = search.toString();
  redirect(
    `/supervisor/exams/${encodeURIComponent(sessionId)}${suffix ? `?${suffix}` : ""}`
  );
}
