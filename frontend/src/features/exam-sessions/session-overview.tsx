import Link from "next/link";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { DetailItem, DetailList } from "@/components/ui/detail-list";
import { StatusBadge } from "@/components/ui/status-badge";
import { formatDateTime } from "@/lib/format";
import {
  EXAM_SESSION_STATUS_BADGE_VARIANT,
  examSessionStatusLabel,
} from "@/features/exam-sessions/constants";
import type { ExamSession } from "@/types";

interface SessionOverviewProps {
  session: ExamSession;
  examTitle: string;
  /** Only provide this when the current role has a valid exam detail page. */
  examHref?: string;
}

export function SessionOverview({
  session,
  examTitle,
  examHref,
}: SessionOverviewProps) {
  return (
    <section
      aria-label="Session overview"
      className="grid gap-5 xl:grid-cols-2"
    >
      <Card>
        <CardHeader>
          <CardTitle>Session overview</CardTitle>
          <CardDescription>
            Session identity and current lifecycle state.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <DetailList>
            <DetailItem label="Lifecycle status">
              <StatusBadge
                tone={
                  EXAM_SESSION_STATUS_BADGE_VARIANT[session.status] ?? "neutral"
                }
              >
                {examSessionStatusLabel(session.status)}
              </StatusBadge>
            </DetailItem>
            <DetailItem label="Exam">
              {examHref ? (
                <Link
                  href={examHref}
                  className="font-medium text-primary underline-offset-4 hover:underline"
                >
                  {examTitle}
                </Link>
              ) : (
                <span className="font-medium">{examTitle}</span>
              )}
            </DetailItem>
            <DetailItem label="Session ID" mono>
              {session.id}
            </DetailItem>
            <DetailItem label="Exam reference" mono>
              {session.exam_id}
            </DetailItem>
          </DetailList>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Schedule and record</CardTitle>
          <CardDescription>
            Planned schedule and recorded lifecycle timestamps.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <DetailList>
            <DetailItem label="Scheduled start">
              {formatDateTime(session.scheduled_start)}
            </DetailItem>
            <DetailItem label="Scheduled end">
              {formatDateTime(session.scheduled_end)}
            </DetailItem>
            <DetailItem label="Started at">
              {formatDateTime(session.started_at)}
            </DetailItem>
            <DetailItem label="Ended at">
              {formatDateTime(session.ended_at)}
            </DetailItem>
            <DetailItem label="Created">
              {formatDateTime(session.created_at)}
            </DetailItem>
            <DetailItem label="Last updated">
              {formatDateTime(session.updated_at)}
            </DetailItem>
          </DetailList>
        </CardContent>
      </Card>
    </section>
  );
}
