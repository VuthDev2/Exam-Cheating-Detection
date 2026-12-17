import type { Metadata } from "next";
import { StudentProfile } from "@/features/profile/student-profile";

export const metadata: Metadata = { title: "Profile" };

export default function StudentProfilePage() {
  return <StudentProfile />;
}