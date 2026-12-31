"""Question bank, score summary, and answer review API tests."""

import unittest
import uuid

from sqlalchemy import create_engine, event as sa_event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import api.dependencies as dependencies
from api.config import Settings
from api.main import create_app
from api.models import Base, User
from api.security import create_access_token, hash_password
from tests.api_client import asgi_request

SECRET = "test-jwt-secret-0123456789abcdef0123456789abcdef"


def make_engine():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @sa_event.listens_for(engine, "connect")
    def _fk(dbapi_connection, _record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    return engine


class QuestionBankApiTests(unittest.TestCase):
    def setUp(self):
        self.engine = make_engine()
        self.Session = sessionmaker(bind=self.engine, expire_on_commit=False)
        session = self.Session()
        self.admin_id = str(uuid.uuid4())
        self.student_id = str(uuid.uuid4())
        session.add_all(
            [
                User(
                    id=self.admin_id,
                    email="admin@example.com",
                    full_name="Admin",
                    password_hash=hash_password("password123"),
                    role="administrator",
                    status="active",
                ),
                User(
                    id=self.student_id,
                    email="student@example.com",
                    full_name="Student",
                    password_hash=hash_password("password123"),
                    role="student",
                    status="active",
                ),
            ]
        )
        session.commit()
        session.close()

        self._orig_engine = dependencies._engine
        self._orig_factory = dependencies._session_factory
        dependencies._engine = None
        dependencies._session_factory = self.Session

        self.app = create_app(
            Settings(
                app_name="Question Bank Test API",
                api_prefix="/api/v1",
                jwt_secret=SECRET,
            )
        )
        self.admin_token = create_access_token(
            subject=self.admin_id, secret=SECRET
        )
        self.student_token = create_access_token(
            subject=self.student_id, secret=SECRET
        )

    def tearDown(self):
        dependencies._engine = self._orig_engine
        dependencies._session_factory = self._orig_factory
        self.engine.dispose()

    def auth(self, token):
        return {"Authorization": "Bearer " + token}

    def create_exam(self, status="draft"):
        response = asgi_request(
            self.app,
            "POST",
            "/api/v1/exams",
            headers=self.auth(self.admin_token),
            json_body={
                "title": "Bank Exam",
                "duration_minutes": 30,
                "status": "draft",
            },
        )
        exam_id = response.json()["id"]
        if status == "published":
            asgi_request(
                self.app,
                "PATCH",
                f"/api/v1/exams/{exam_id}",
                headers=self.auth(self.admin_token),
                json_body={"status": "published"},
            )
        return exam_id

    def test_create_list_delete_bank_item(self):
        created = asgi_request(
            self.app,
            "POST",
            "/api/v1/question-bank",
            headers=self.auth(self.admin_token),
            json_body={
                "question_type": "multiple_choice",
                "prompt": "2 + 2?",
                "marks": 2,
                "options": [
                    {"text": "4", "is_correct": True},
                    {"text": "5", "is_correct": False},
                ],
            },
        )
        self.assertEqual(created.status_code, 201)
        item = created.json()
        self.assertEqual(item["requires_manual_grading"], False)

        listed = asgi_request(
            self.app,
            "GET",
            "/api/v1/question-bank",
            headers=self.auth(self.admin_token),
        )
        self.assertEqual(listed.status_code, 200)
        self.assertEqual([row["id"] for row in listed.json()], [item["id"]])

        deleted = asgi_request(
            self.app,
            "DELETE",
            f"/api/v1/question-bank/{item['id']}",
            headers=self.auth(self.admin_token),
        )
        self.assertEqual(deleted.status_code, 204)

    def test_invalid_bank_item_is_rejected(self):
        response = asgi_request(
            self.app,
            "POST",
            "/api/v1/question-bank",
            headers=self.auth(self.admin_token),
            json_body={
                "question_type": "multiple_choice",
                "prompt": "Bad",
                "marks": 1,
                "options": [
                    {"text": "A", "is_correct": True},
                    {"text": "B", "is_correct": True},
                ],
            },
        )
        self.assertEqual(response.status_code, 409)

    def test_copy_bank_item_into_draft_exam(self):
        bank_item = asgi_request(
            self.app,
            "POST",
            "/api/v1/question-bank",
            headers=self.auth(self.admin_token),
            json_body={
                "question_type": "multiple_choice",
                "prompt": "Capital of France?",
                "marks": 2,
                "options": [
                    {"text": "Paris", "is_correct": True},
                    {"text": "Rome", "is_correct": False},
                ],
            },
        ).json()
        exam_id = self.create_exam()
        copied = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exams/{exam_id}/questions/from-bank",
            headers=self.auth(self.admin_token),
            json_body={"item_ids": [bank_item["id"]]},
        )
        self.assertEqual(copied.status_code, 201)
        self.assertEqual(copied.json()["imported"], 1)
        question = copied.json()["questions"][0]
        self.assertEqual(question["prompt"], "Capital of France?")
        self.assertEqual(len(question["options"]), 2)

        answer = asgi_request(
            self.app,
            "GET",
            f"/api/v1/exams/{exam_id}/questions/{question['id']}/correct-answer",
            headers=self.auth(self.admin_token),
        ).json()
        self.assertEqual(len(answer["correct_option_ids"]), 1)

        published_exam_id = self.create_exam(status="published")
        rejected = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exams/{published_exam_id}/questions/from-bank",
            headers=self.auth(self.admin_token),
            json_body={"item_ids": [bank_item["id"]]},
        )
        self.assertEqual(rejected.status_code, 409)

    def test_copy_each_question_type_into_draft_exam(self):
        payloads = [
            {
                "question_type": "multiple_select",
                "prompt": "Primes?",
                "marks": 2,
                "options": [
                    {"text": "2", "is_correct": True},
                    {"text": "3", "is_correct": True},
                    {"text": "4", "is_correct": False},
                ],
            },
            {
                "question_type": "true_false",
                "prompt": "Sky is blue.",
                "marks": 1,
                "options": [
                    {"text": "True", "is_correct": True},
                    {"text": "False", "is_correct": False},
                ],
            },
            {
                "question_type": "short_answer",
                "prompt": "Capital of Japan?",
                "marks": 1,
                "accepted_text_answers": ["Tokyo"],
            },
            {
                "question_type": "long_answer",
                "prompt": "Explain gravity.",
                "marks": 5,
            },
        ]
        item_ids = []
        for payload in payloads:
            created = asgi_request(
                self.app,
                "POST",
                "/api/v1/question-bank",
                headers=self.auth(self.admin_token),
                json_body=payload,
            )
            self.assertEqual(created.status_code, 201)
            item_ids.append(created.json()["id"])

        exam_id = self.create_exam()
        copied = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exams/{exam_id}/questions/from-bank",
            headers=self.auth(self.admin_token),
            json_body={"item_ids": item_ids},
        )
        self.assertEqual(copied.status_code, 201)
        questions = copied.json()["questions"]
        self.assertEqual(copied.json()["imported"], 4)
        self.assertEqual(
            [question["question_type"] for question in questions],
            ["multiple_select", "true_false", "short_answer", "long_answer"],
        )

        select_answer = asgi_request(
            self.app,
            "GET",
            f"/api/v1/exams/{exam_id}/questions/{questions[0]['id']}/correct-answer",
            headers=self.auth(self.admin_token),
        ).json()
        self.assertEqual(len(select_answer["correct_option_ids"]), 2)

        short_answer = asgi_request(
            self.app,
            "GET",
            f"/api/v1/exams/{exam_id}/questions/{questions[2]['id']}/correct-answer",
            headers=self.auth(self.admin_token),
        ).json()
        self.assertEqual(short_answer["accepted_text_answers"], ["Tokyo"])

        long_answer = asgi_request(
            self.app,
            "GET",
            f"/api/v1/exams/{exam_id}/questions/{questions[3]['id']}/correct-answer",
            headers=self.auth(self.admin_token),
        ).json()
        self.assertEqual(long_answer["requires_manual_grading"], True)

    def test_score_summary_route_is_admin_only(self):
        forbidden = asgi_request(
            self.app,
            "GET",
            "/api/v1/results/summary",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(forbidden.status_code, 403)
        allowed = asgi_request(
            self.app,
            "GET",
            "/api/v1/results/summary",
            headers=self.auth(self.admin_token),
        )
        self.assertEqual(allowed.status_code, 200)
        self.assertEqual(allowed.json(), [])

    def test_student_review_hidden_for_unknown_attempt(self):
        response = asgi_request(
            self.app,
            "GET",
            f"/api/v1/me/results/{uuid.uuid4()}/review",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(response.status_code, 404)


if __name__ == "__main__":
    unittest.main()
