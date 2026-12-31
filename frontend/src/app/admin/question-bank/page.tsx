import type { Metadata } from "next";
import { QuestionBankManagement } from "@/features/question-bank/question-bank-management";

export const metadata: Metadata = { title: "Question bank" };

export default function AdminQuestionBankPage() {
  return <QuestionBankManagement />;
}
