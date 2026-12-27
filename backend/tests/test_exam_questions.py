"""Stage EX-2A: exam question and option API tests."""

import unittest
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import create_engine, event as sa_event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import api.dependencies as dependencies
from api.config import Settings
from api.main import create_app
from api.models import Base, User
from api.models.exam import Exam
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


def seed_users(test):
    test.session.add_all(
        [
            User(
                id=test.admin_id,
                email="admin@example.com",
                full_name="Admin",
                password_hash=hash_password("password123"),
                role="administrator",
                status="active",
            ),
            User(
                id=test.supervisor_id,
                email="supervisor@example.com",
                full_name="Supervisor",
                password_hash=hash_password("password123"),
                role="supervisor",
                status="active",
            ),
            User(
                id=test.student_id,
                email="student@example.com",
                full_name="Student",
                password_hash=hash_password("password123"),
                role="student",
                status="active",
            ),
        ]
    )
    test.session.commit()
    test.session.close()


class ExamQuestionApiTests(unittest.TestCase):
    def setUp(self):
        self.engine = make_engine()
        self.Session = sessionmaker(
            bind=self.engine, expire_on_commit=False
        )
        self.session = self.Session()

        self.admin_id = str(uuid.uuid4())
        self.supervisor_id = str(uuid.uuid4())
        self.student_id = str(uuid.uuid4())
        seed_users(self)

        self._orig_engine = dependencies._engine
        self._orig_factory = dependencies._session_factory
        dependencies._engine = None
        dependencies._session_factory = self.Session

        self.app = create_app(
            Settings(
                app_name="Exam Question Test API",
                api_prefix="/api/v1",
                jwt_secret=SECRET,
            )
        )
        self.admin_token = create_access_token(
            subject=self.admin_id, secret=SECRET
        )
        self.supervisor_token = create_access_token(
            subject=self.supervisor_id, secret=SECRET
        )
        self.student_token = create_access_token(
            subject=self.student_id, secret=SECRET
        )

        exam_response = asgi_request(
            self.app,
            "POST",
            "/api/v1/exams",
            headers={"Authorization": "Bearer " + self.admin_token},
            json_body={
                "title": "Draft Exam",
                "duration_minutes": 60,
                "status": "draft",
            },
        )
        self.exam_id = exam_response.json()["id"]

    def tearDown(self):
        dependencies._engine = self._orig_engine
        dependencies._session_factory = self._orig_factory
        self.engine.dispose()

    def auth(self, token):
        return {"Authorization": "Bearer " + token}

    def create_question(self, token=None, **overrides):
        payload = {
            "question_type": "multiple_choice",
            "prompt": "What is 2 + 2?",
            "marks": 1,
            "position": 1,
            "is_required": True,
        }
        payload.update(overrides)
        return asgi_request(
            self.app,
            "POST",
            f"/api/v1/exams/{self.exam_id}/questions",
            headers=self.auth(token or self.admin_token),
            json_body=payload,
        )

    def test_admin_creates_question(self):
        response = self.create_question()
        self.assertEqual(response.status_code, 201)
        data = response.json()
        self.assertEqual(data["question_type"], "multiple_choice")
        self.assertEqual(data["marks"], 1)
        self.assertEqual(data["position"], 1)
        self.assertEqual(data["options"], [])

    def test_student_cannot_create_question(self):
        response = self.create_question(token=self.student_token)
        self.assertEqual(response.status_code, 403)

    def test_supervisor_cannot_create_question(self):
        response = self.create_question(token=self.supervisor_token)
        self.assertEqual(response.status_code, 403)

    def test_invalid_question_type_rejected(self):
        response = self.create_question(question_type="essay")
        self.assertEqual(response.status_code, 422)

    def test_invalid_marks_rejected(self):
        response = self.create_question(marks=0)
        self.assertEqual(response.status_code, 422)

    def test_invalid_position_rejected(self):
        response = self.create_question(position=0)
        self.assertEqual(response.status_code, 422)

    def test_duplicate_position_conflicts(self):
        first = self.create_question(position=1)
        self.assertEqual(first.status_code, 201)
        second = self.create_question(
            prompt="Another question", position=1
        )
        self.assertEqual(second.status_code, 409)

    def test_list_questions_requires_exam_read(self):
        self.create_question()
        response = asgi_request(
            self.app,
            "GET",
            f"/api/v1/exams/{self.exam_id}/questions",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(response.status_code, 403)

    def test_admin_lists_questions(self):
        self.create_question()
        response = asgi_request(
            self.app,
            "GET",
            f"/api/v1/exams/{self.exam_id}/questions",
            headers=self.auth(self.admin_token),
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()), 1)

    def test_create_option(self):
        question = self.create_question().json()
        response = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exams/{self.exam_id}/questions/{question['id']}/options",
            headers=self.auth(self.admin_token),
            json_body={"option_text": "4", "position": 1},
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["option_text"], "4")

    def test_empty_option_text_rejected(self):
        question = self.create_question().json()
        response = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exams/{self.exam_id}/questions/{question['id']}/options",
            headers=self.auth(self.admin_token),
            json_body={"option_text": "", "position": 1},
        )
        self.assertEqual(response.status_code, 422)

    def test_duplicate_option_position_conflicts(self):
        question = self.create_question().json()
        first = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exams/{self.exam_id}/questions/{question['id']}/options",
            headers=self.auth(self.admin_token),
            json_body={"option_text": "4", "position": 1},
        )
        self.assertEqual(first.status_code, 201)
        second = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exams/{self.exam_id}/questions/{question['id']}/options",
            headers=self.auth(self.admin_token),
            json_body={"option_text": "5", "position": 1},
        )
        self.assertEqual(second.status_code, 409)

    def test_published_exam_question_create_rejected(self):
        publish = asgi_request(
            self.app,
            "PATCH",
            f"/api/v1/exams/{self.exam_id}",
            headers=self.auth(self.admin_token),
            json_body={"status": "published"},
        )
        self.assertEqual(publish.status_code, 200)
        response = self.create_question()
        self.assertEqual(response.status_code, 409)

    def test_delete_question(self):
        question = self.create_question().json()
        response = asgi_request(
            self.app,
            "DELETE",
            f"/api/v1/exams/{self.exam_id}/questions/{question['id']}",
            headers=self.auth(self.admin_token),
        )
        self.assertEqual(response.status_code, 204)
        followup = asgi_request(
            self.app,
            "GET",
            f"/api/v1/exams/{self.exam_id}/questions/{question['id']}",
            headers=self.auth(self.admin_token),
        )
        self.assertEqual(followup.status_code, 404)

    def test_delete_exam_removes_questions(self):
        self.create_question()
        response = asgi_request(
            self.app,
            "DELETE",
            f"/api/v1/exams/{self.exam_id}",
            headers=self.auth(self.admin_token),
        )
        self.assertEqual(response.status_code, 204)

    def test_reorder_questions(self):
        first = self.create_question(
            prompt="First", position=1
        ).json()
        second = self.create_question(
            prompt="Second", position=2
        ).json()
        response = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exams/{self.exam_id}/questions/reorder",
            headers=self.auth(self.admin_token),
            json_body={
                "question_ids": [second["id"], first["id"]]
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [item["prompt"] for item in response.json()],
            ["Second", "First"],
        )
        self.assertEqual(
            [item["position"] for item in response.json()], [1, 2]
        )

    def test_reorder_questions_rejects_missing_ids(self):
        first = self.create_question(position=1).json()
        self.create_question(prompt="Second", position=2)
        response = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exams/{self.exam_id}/questions/reorder",
            headers=self.auth(self.admin_token),
            json_body={"question_ids": [first["id"]]},
        )
        self.assertEqual(response.status_code, 409)

    def test_reorder_questions_rejects_duplicates(self):
        first = self.create_question(position=1).json()
        response = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exams/{self.exam_id}/questions/reorder",
            headers=self.auth(self.admin_token),
            json_body={
                "question_ids": [first["id"], first["id"]]
            },
        )
        self.assertEqual(response.status_code, 409)

    def test_reorder_questions_rejects_cross_exam_id(self):
        first = self.create_question(position=1).json()
        other_exam = asgi_request(
            self.app,
            "POST",
            "/api/v1/exams",
            headers=self.auth(self.admin_token),
            json_body={
                "title": "Other Exam",
                "duration_minutes": 60,
                "status": "draft",
            },
        ).json()["id"]
        other_question = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exams/{other_exam}/questions",
            headers=self.auth(self.admin_token),
            json_body={
                "question_type": "short_answer",
                "prompt": "Other",
                "marks": 1,
                "position": 1,
            },
        ).json()
        response = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exams/{self.exam_id}/questions/reorder",
            headers=self.auth(self.admin_token),
            json_body={
                "question_ids": [
                    first["id"],
                    other_question["id"],
                ]
            },
        )
        self.assertEqual(response.status_code, 409)

    def test_reorder_options(self):
        question = self.create_question().json()
        first = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exams/{self.exam_id}/questions/{question['id']}/options",
            headers=self.auth(self.admin_token),
            json_body={"option_text": "A", "position": 1},
        ).json()
        second = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exams/{self.exam_id}/questions/{question['id']}/options",
            headers=self.auth(self.admin_token),
            json_body={"option_text": "B", "position": 2},
        ).json()
        response = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exams/{self.exam_id}/questions/{question['id']}/options/reorder",
            headers=self.auth(self.admin_token),
            json_body={"option_ids": [second["id"], first["id"]]},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [item["option_text"] for item in response.json()],
            ["B", "A"],
        )

    def test_true_false_requires_exactly_two_options(self):
        question = self.create_question(
            question_type="true_false", position=1
        ).json()
        asgi_request(
            self.app,
            "POST",
            f"/api/v1/exams/{self.exam_id}/questions/{question['id']}/options",
            headers=self.auth(self.admin_token),
            json_body={"option_text": "True", "position": 1},
        )
        asgi_request(
            self.app,
            "POST",
            f"/api/v1/exams/{self.exam_id}/questions/{question['id']}/options",
            headers=self.auth(self.admin_token),
            json_body={"option_text": "False", "position": 2},
        )
        third = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exams/{self.exam_id}/questions/{question['id']}/options",
            headers=self.auth(self.admin_token),
            json_body={"option_text": "Maybe", "position": 3},
        )
        self.assertEqual(third.status_code, 409)
        update = asgi_request(
            self.app,
            "PATCH",
            f"/api/v1/exams/{self.exam_id}/questions/{question['id']}",
            headers=self.auth(self.admin_token),
            json_body={"question_type": "true_false"},
        )
        self.assertEqual(update.status_code, 200)

    def test_type_change_to_objective_requires_options(self):
        question = self.create_question(
            question_type="short_answer", position=1
        ).json()
        response = asgi_request(
            self.app,
            "PATCH",
            f"/api/v1/exams/{self.exam_id}/questions/{question['id']}",
            headers=self.auth(self.admin_token),
            json_body={"question_type": "multiple_choice"},
        )
        self.assertEqual(response.status_code, 409)

    def test_option_deletion_respects_minimum(self):
        question = self.create_question(
            question_type="multiple_choice", position=1
        ).json()
        first = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exams/{self.exam_id}/questions/{question['id']}/options",
            headers=self.auth(self.admin_token),
            json_body={"option_text": "A", "position": 1},
        ).json()
        second = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exams/{self.exam_id}/questions/{question['id']}/options",
            headers=self.auth(self.admin_token),
            json_body={"option_text": "B", "position": 2},
        ).json()
        # change type now that two options exist
        asgi_request(
            self.app,
            "PATCH",
            f"/api/v1/exams/{self.exam_id}/questions/{question['id']}",
            headers=self.auth(self.admin_token),
            json_body={"question_type": "multiple_choice"},
        )
        delete = asgi_request(
            self.app,
            "DELETE",
            f"/api/v1/exams/{self.exam_id}/questions/{question['id']}/options/{second['id']}",
            headers=self.auth(self.admin_token),
        )
        self.assertEqual(delete.status_code, 409)
        # deletion allowed when more than minimum remain
        third = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exams/{self.exam_id}/questions/{question['id']}/options",
            headers=self.auth(self.admin_token),
            json_body={"option_text": "C", "position": 3},
        ).json()
        delete_ok = asgi_request(
            self.app,
            "DELETE",
            f"/api/v1/exams/{self.exam_id}/questions/{question['id']}/options/{third['id']}",
            headers=self.auth(self.admin_token),
        )
        self.assertEqual(delete_ok.status_code, 204)


    def test_correct_answer_crud_admin(self):
        question = self.create_question().json()
        option = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exams/{self.exam_id}/questions/{question['id']}/options",
            headers=self.auth(self.admin_token),
            json_body={"option_text": "Four", "position": 1},
        ).json()
        create = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exams/{self.exam_id}/questions/{question['id']}/correct-answer",
            headers=self.auth(self.admin_token),
            json_body={
                "correct_option_ids": [option["id"]],
                "requires_manual_grading": False,
            },
        )
        self.assertEqual(create.status_code, 201)
        self.assertEqual(
            create.json()["correct_option_ids"], [option["id"]]
        )
        get = asgi_request(
            self.app,
            "GET",
            f"/api/v1/exams/{self.exam_id}/questions/{question['id']}/correct-answer",
            headers=self.auth(self.admin_token),
        )
        self.assertEqual(get.status_code, 200)
        update = asgi_request(
            self.app,
            "PATCH",
            f"/api/v1/exams/{self.exam_id}/questions/{question['id']}/correct-answer",
            headers=self.auth(self.admin_token),
            json_body={
                "correct_option_ids": [option["id"]],
                "requires_manual_grading": False,
            },
        )
        self.assertEqual(update.status_code, 200)
        delete = asgi_request(
            self.app,
            "DELETE",
            f"/api/v1/exams/{self.exam_id}/questions/{question['id']}/correct-answer",
            headers=self.auth(self.admin_token),
        )
        self.assertEqual(delete.status_code, 204)
        missing = asgi_request(
            self.app,
            "GET",
            f"/api/v1/exams/{self.exam_id}/questions/{question['id']}/correct-answer",
            headers=self.auth(self.admin_token),
        )
        self.assertEqual(missing.status_code, 404)

    def test_correct_answer_role_restrictions(self):
        question = self.create_question().json()
        option = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exams/{self.exam_id}/questions/{question['id']}/options",
            headers=self.auth(self.admin_token),
            json_body={"option_text": "Four", "position": 1},
        ).json()
        asgi_request(
            self.app,
            "POST",
            f"/api/v1/exams/{self.exam_id}/questions/{question['id']}/correct-answer",
            headers=self.auth(self.admin_token),
            json_body={
                "correct_option_ids": [option["id"]],
                "requires_manual_grading": False,
            },
        )
        for token in (self.supervisor_token, self.student_token):
            get = asgi_request(
                self.app,
                "GET",
                f"/api/v1/exams/{self.exam_id}/questions/{question['id']}/correct-answer",
                headers=self.auth(token),
            )
            self.assertEqual(get.status_code, 403)

    def test_correct_answer_invalid_option_rejected(self):
        question = self.create_question().json()
        response = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exams/{self.exam_id}/questions/{question['id']}/correct-answer",
            headers=self.auth(self.admin_token),
            json_body={
                "correct_option_ids": [str(uuid.uuid4())],
                "requires_manual_grading": False,
            },
        )
        self.assertEqual(response.status_code, 409)

    def test_correct_answer_multiple_choice_requires_one(self):
        question = self.create_question().json()
        first = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exams/{self.exam_id}/questions/{question['id']}/options",
            headers=self.auth(self.admin_token),
            json_body={"option_text": "A", "position": 1},
        ).json()
        second = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exams/{self.exam_id}/questions/{question['id']}/options",
            headers=self.auth(self.admin_token),
            json_body={"option_text": "B", "position": 2},
        ).json()
        response = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exams/{self.exam_id}/questions/{question['id']}/correct-answer",
            headers=self.auth(self.admin_token),
            json_body={
                "correct_option_ids": [first["id"], second["id"]],
                "requires_manual_grading": False,
            },
        )
        self.assertEqual(response.status_code, 409)

    def test_correct_answer_short_answer(self):
        question = self.create_question(
            question_type="short_answer", position=1
        ).json()
        create = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exams/{self.exam_id}/questions/{question['id']}/correct-answer",
            headers=self.auth(self.admin_token),
            json_body={
                "accepted_text_answers": ["4", "four"],
                "requires_manual_grading": False,
            },
        )
        self.assertEqual(create.status_code, 201)
        self.assertEqual(
            create.json()["accepted_text_answers"], ["4", "four"]
        )

    def test_correct_answer_long_answer_manual(self):
        question = self.create_question(
            question_type="long_answer", position=1
        ).json()
        create = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exams/{self.exam_id}/questions/{question['id']}/correct-answer",
            headers=self.auth(self.admin_token),
            json_body={"requires_manual_grading": True},
        )
        self.assertEqual(create.status_code, 201)
        self.assertTrue(
            create.json()["requires_manual_grading"]
        )

    def test_correct_answer_published_exam_rejected(self):
        question = self.create_question().json()
        option = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exams/{self.exam_id}/questions/{question['id']}/options",
            headers=self.auth(self.admin_token),
            json_body={"option_text": "Four", "position": 1},
        ).json()
        # publish exam
        asgi_request(
            self.app,
            "PATCH",
            f"/api/v1/exams/{self.exam_id}",
            headers=self.auth(self.admin_token),
            json_body={"status": "published"},
        )
        response = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exams/{self.exam_id}/questions/{question['id']}/correct-answer",
            headers=self.auth(self.admin_token),
            json_body={
                "correct_option_ids": [option["id"]],
                "requires_manual_grading": False,
            },
        )
        self.assertEqual(response.status_code, 409)

    def test_question_response_does_not_include_answer_key(self):
        question = self.create_question().json()
        self.assertNotIn("correct_option_ids", question)
        self.assertNotIn("accepted_text_answers", question)
        self.assertNotIn("requires_manual_grading", question)

    def import_questions(self, content, token=None):
        return asgi_request(
            self.app,
            "POST",
            f"/api/v1/exams/{self.exam_id}/questions/import",
            headers=self.auth(token or self.admin_token),
            json_body={"content": content},
        )

    def test_import_csv_creates_questions_options_and_answers(self):
        csv_content = (
            "question_type,prompt,marks,is_required,options,correct_answers\n"
            "multiple_choice,What is 2 + 2?,1,true,3|4|5,2\n"
            "multiple_select,Select even numbers,2,false,1|2|3|4,2|4\n"
            "true_false,The sky is blue,1,true,True|False,1\n"
            "short_answer,Name the capital,2,true,,Paris|paris\n"
            "long_answer,Explain your answer,5,true,,\n"
        )
        response = self.import_questions(csv_content)
        self.assertEqual(response.status_code, 201, response.body)
        data = response.json()
        self.assertEqual(data["imported"], 5)
        questions = data["questions"]
        self.assertEqual(
            [q["question_type"] for q in questions],
            [
                "multiple_choice",
                "multiple_select",
                "true_false",
                "short_answer",
                "long_answer",
            ],
        )
        self.assertEqual([q["position"] for q in questions], [1, 2, 3, 4, 5])
        self.assertEqual(
            [o["option_text"] for o in questions[0]["options"]],
            ["3", "4", "5"],
        )
        self.assertEqual(
            [o["option_text"] for o in questions[2]["options"]],
            ["True", "False"],
        )
        self.assertFalse(questions[1]["is_required"])

        mc = questions[0]
        config = asgi_request(
            self.app,
            "GET",
            f"/api/v1/exams/{self.exam_id}/questions/{mc['id']}/correct-answer",
            headers=self.auth(self.admin_token),
        )
        self.assertEqual(config.status_code, 200)
        self.assertEqual(
            config.json()["correct_option_ids"], [mc["options"][1]["id"]]
        )

        ms = questions[1]
        ms_config = asgi_request(
            self.app,
            "GET",
            f"/api/v1/exams/{self.exam_id}/questions/{ms['id']}/correct-answer",
            headers=self.auth(self.admin_token),
        )
        self.assertEqual(
            ms_config.json()["correct_option_ids"],
            [ms["options"][1]["id"], ms["options"][3]["id"]],
        )

        short = questions[3]
        short_config = asgi_request(
            self.app,
            "GET",
            f"/api/v1/exams/{self.exam_id}/questions/{short['id']}/correct-answer",
            headers=self.auth(self.admin_token),
        )
        self.assertEqual(
            short_config.json()["accepted_text_answers"],
            ["Paris", "paris"],
        )

        long = questions[4]
        long_config = asgi_request(
            self.app,
            "GET",
            f"/api/v1/exams/{self.exam_id}/questions/{long['id']}/correct-answer",
            headers=self.auth(self.admin_token),
        )
        self.assertTrue(long_config.json()["requires_manual_grading"])

    def test_import_json_creates_questions(self):
        payload = [
            {
                "question_type": "multiple_choice",
                "prompt": "Capital of France?",
                "marks": 1,
                "options": ["Paris", "Rome"],
                "correct_answers": [1],
            },
            {
                "question_type": "short_answer",
                "prompt": "2 + 2 = ?",
                "marks": 1,
                "correct_answers": ["4", "four"],
            },
        ]
        import json as json_module

        response = self.import_questions(json_module.dumps(payload))
        self.assertEqual(response.status_code, 201, response.body)
        data = response.json()
        self.assertEqual(data["imported"], 2)
        self.assertEqual(data["questions"][0]["options"][0]["option_text"], "Paris")

    def test_import_invalid_row_rejects_whole_file(self):
        csv_content = (
            "question_type,prompt,marks,options,correct_answers\n"
            "multiple_choice,Good question,1,A|B,1\n"
            "multiple_choice,Bad question,1,A|B,3\n"
        )
        response = self.import_questions(csv_content)
        self.assertEqual(response.status_code, 400)
        error = response.json()["error"]
        self.assertEqual(error["code"], "invalid_import")
        self.assertEqual(error["details"][0]["row"], 3)
        list_response = asgi_request(
            self.app,
            "GET",
            f"/api/v1/exams/{self.exam_id}/questions",
            headers=self.auth(self.admin_token),
        )
        self.assertEqual(list_response.json(), [])

    def test_import_rejects_bad_columns(self):
        response = self.import_questions("question_type,prompt\nmultiple_choice,Hi\n")
        self.assertEqual(response.status_code, 400)
        self.assertIn("marks", response.json()["error"]["details"][0]["message"])
        response = self.import_questions(
            "question_type,prompt,marks,unexpected\nmultiple_choice,Hi,1,x\n"
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn(
            "unexpected", response.json()["error"]["details"][0]["message"]
        )

    def test_import_requires_admin(self):
        csv_content = (
            "question_type,prompt,marks,options,correct_answers\n"
            "multiple_choice,Q,1,A|B,1\n"
        )
        self.assertEqual(
            self.import_questions(csv_content, token=self.student_token).status_code,
            403,
        )
        self.assertEqual(
            self.import_questions(csv_content, token=self.supervisor_token).status_code,
            403,
        )

    def test_import_rejected_for_published_exam(self):
        asgi_request(
            self.app,
            "PATCH",
            f"/api/v1/exams/{self.exam_id}",
            headers=self.auth(self.admin_token),
            json_body={"status": "published"},
        )
        response = self.import_questions(
            "question_type,prompt,marks,options,correct_answers\n"
            "multiple_choice,Q,1,A|B,1\n"
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["error"]["code"], "exam_not_draft")

    def test_import_appends_after_existing_questions(self):
        self.create_question(position=1)
        response = self.import_questions(
            "question_type,prompt,marks,options,correct_answers\n"
            "multiple_choice,Q,1,A|B,1\n"
        )
        self.assertEqual(response.status_code, 201, response.body)
        self.assertEqual(response.json()["questions"][0]["position"], 2)
        list_response = asgi_request(
            self.app,
            "GET",
            f"/api/v1/exams/{self.exam_id}/questions",
            headers=self.auth(self.admin_token),
        )
        self.assertEqual(len(list_response.json()), 2)


if __name__ == "__main__":
    unittest.main()