"""SQLAlchemy models for the Online Exam Monitoring Platform.

Importing this package registers every model on the shared
Base metadata. Relationship directions:

  User 1—N Exam (creator), User 1—N Participant (student),
  User 1—N SupervisorReview (reviewer)
  Exam 1—N ExamSession 1—N Participant 1—0..1 MonitoringSession
  MonitoringSession 1—N MonitoringEvent
  MonitoringSession 1—N SupervisorReview (always)
  MonitoringEvent 0..1—N SupervisorReview (optional target)

Audit records (events, reviews) have no cascade deletion: no
relationship sets cascade="all, delete-orphan", so deleting a
parent object through these relationships cannot silently erase
history. Deletion policy is an application decision, not an ORM
side effect.
"""

from api.models.auth_session import AuthSession
from api.models.base import Base
from api.models.exam import Exam
from api.models.exam_question import ExamQuestion
from api.models.exam_question_correct_answer import (
    ExamQuestionCorrectAnswer
)
from api.models.exam_question_option import ExamQuestionOption
from api.models.exam_session import ExamSession
from api.models.exam_attempt import ExamAttempt
from api.models.exam_answer import ExamAnswer
from api.models.exam_result import (
    ExamResult, ExamResultPublication
)
from api.models.exam_grading import (
    ExamAttemptGrade, ExamGradeAuditLog, ExamQuestionGrade
)
from api.models.exam_session_supervisor import ExamSessionSupervisor
from api.models.login_attempt import LoginAttempt
from api.models.monitoring_event import MonitoringEvent
from api.models.monitoring_session import MonitoringSession
from api.models.monitoring_notice_acknowledgement import (
    MonitoringNoticeAcknowledgement
)
from api.models.monitoring_data_access_audit import (
    MonitoringDataAccessAudit
)
from api.models.participant import Participant
from api.models.question_bank_item import QuestionBankItem
from api.models.retention_policy import RetentionPolicy
from api.models.supervisor_review import SupervisorReview
from api.models.user import User

__all__ = [
    "AuthSession",
    "Base",
    "User",
    "Exam",
    "ExamAnswer",
    "ExamResult",
    "ExamResultPublication",
    "ExamAttemptGrade",
    "ExamGradeAuditLog",
    "ExamQuestionGrade",
    "ExamAttempt",
    "ExamQuestion",
    "ExamQuestionCorrectAnswer",
    "ExamQuestionOption",
    "ExamSession",
    "ExamSessionSupervisor",
    "LoginAttempt",
    "Participant",
    "QuestionBankItem",
    "MonitoringSession",
    "MonitoringEvent",
    "SupervisorReview",
]
