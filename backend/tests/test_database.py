"""Stage 8.3-E1: database foundation tests.

No PostgreSQL server is needed. Engine creation is checked
without connecting (SQLite in-memory URL, never touched), and
session behavior uses a mock session.
"""

import os
import unittest
from unittest.mock import MagicMock, patch

import api.dependencies as dependencies
from api.config import Settings
from api.database import (
    DatabaseNotConfiguredError,
    get_database_url,
    make_engine,
    make_session_factory,
)


class DatabaseConfigTests(unittest.TestCase):

    def test_api_imports_without_database_url(self):
        self.assertNotIn("DATABASE_URL", os.environ)
        import api.main  # noqa: F401
        self.assertEqual(Settings().database_url, "")

    def test_missing_url_raises_clear_error(self):
        with patch("api.database.settings") as mock_settings:
            mock_settings.database_url = ""
            with self.assertRaises(DatabaseNotConfiguredError) as caught:
                get_database_url()
        self.assertIn("DATABASE_URL", str(caught.exception))

    def test_engine_factory_uses_pool_pre_ping(self):
        engine = make_engine("sqlite://")
        try:
            self.assertTrue(engine.pool._pre_ping)
            factory = make_session_factory(engine)
            session = factory()
            try:
                self.assertIsNotNone(session)
            finally:
                session.close()
        finally:
            engine.dispose()

    def test_missing_url_blocks_engine_creation(self):
        with patch("api.database.settings") as mock_settings:
            mock_settings.database_url = ""
            with self.assertRaises(DatabaseNotConfiguredError):
                make_engine()


class SessionDependencyTests(unittest.TestCase):

    def setUp(self):
        self.session = MagicMock(spec=["rollback", "close", "commit"])
        self.factory = MagicMock(return_value=self.session)
        self._original_factory = dependencies._session_factory
        dependencies._session_factory = self.factory

    def tearDown(self):
        dependencies._session_factory = self._original_factory

    def test_session_is_closed_after_normal_use(self):
        gen = dependencies.get_db()
        yielded = next(gen)
        self.assertIs(yielded, self.session)
        with self.assertRaises(StopIteration):
            next(gen)
        self.session.close.assert_called_once()

    def test_session_rolls_back_on_exception(self):
        gen = dependencies.get_db()
        next(gen)
        with self.assertRaises(RuntimeError):
            gen.throw(RuntimeError("request failed"))
        self.session.rollback.assert_called_once()
        self.session.close.assert_called_once()

    def test_session_is_not_auto_committed(self):
        gen = dependencies.get_db()
        next(gen)
        with self.assertRaises(StopIteration):
            next(gen)
        self.session.commit.assert_not_called()


class HealthRouteTests(unittest.TestCase):

    def test_health_route_unchanged(self):
        import api.main as api_main

        paths = sorted(api_main.app.openapi()["paths"])
        self.assertEqual(
            paths,
            [
                '/api/v1/auth/login',
                '/api/v1/auth/logout',
                '/api/v1/auth/me',
                '/api/v1/auth/sessions',
                '/api/v1/auth/sessions/{session_id}',
                '/api/v1/exam-attempts/{attempt_id}/finalize',
                '/api/v1/exam-attempts/{attempt_id}/grade',
                '/api/v1/exam-attempts/{attempt_id}/grading',
                '/api/v1/exam-attempts/{attempt_id}/manual-grading',
                '/api/v1/exam-attempts/{attempt_id}/manual-grading/questions/{question_id}',
                '/api/v1/exam-attempts/{attempt_id}/publications',
                '/api/v1/exam-attempts/{attempt_id}/publish',
                '/api/v1/exam-attempts/{attempt_id}/result',
                '/api/v1/exam-sessions',
                '/api/v1/exam-sessions/finish-expired',
                '/api/v1/exam-sessions/{session_id}',
                '/api/v1/exam-sessions/{session_id}/attempt',
                '/api/v1/exam-sessions/{session_id}/attempt/answers',
                '/api/v1/exam-sessions/{session_id}/attempt/answers/{question_id}',
                '/api/v1/exam-sessions/{session_id}/attempt/questions',
                '/api/v1/exam-sessions/{session_id}/attempt/receipt',
                '/api/v1/exam-sessions/{session_id}/attempt/submit',
                '/api/v1/exam-sessions/{session_id}/cancel',
                '/api/v1/exam-sessions/{session_id}/finish',
                '/api/v1/exam-sessions/{session_id}/join',
                '/api/v1/exam-sessions/{session_id}/monitoring-notice-acknowledgement',
                '/api/v1/exam-sessions/{session_id}/monitoring-session',
                '/api/v1/exam-sessions/{session_id}/monitoring-sessions',
                '/api/v1/exam-sessions/{session_id}/participants',
                '/api/v1/exam-sessions/{session_id}/participation',
                '/api/v1/exam-sessions/{session_id}/start',
                '/api/v1/exam-sessions/{session_id}/student-context',
                '/api/v1/exam-sessions/{session_id}/submit',
                '/api/v1/exam-sessions/{session_id}/supervisors',
                '/api/v1/exam-sessions/{session_id}/supervisors/{supervisor_id}',
                '/api/v1/exams',
                '/api/v1/exams/{exam_id}',
                '/api/v1/exams/{exam_id}/questions',
                '/api/v1/exams/{exam_id}/questions/import',
                '/api/v1/exams/{exam_id}/questions/reorder',
                '/api/v1/exams/{exam_id}/questions/{question_id}',
                '/api/v1/exams/{exam_id}/questions/{question_id}/correct-answer',
                '/api/v1/exams/{exam_id}/questions/{question_id}/options',
                '/api/v1/exams/{exam_id}/questions/{question_id}/options/reorder',
                '/api/v1/exams/{exam_id}/questions/{question_id}/options/{option_id}',
                '/api/v1/health',
                '/api/v1/me/exam-sessions',
                '/api/v1/me/monitoring-sessions',
                '/api/v1/me/results',
                '/api/v1/me/results/{attempt_id}',
                '/api/v1/monitoring-sessions/{monitoring_session_id}',
                '/api/v1/monitoring-sessions/{monitoring_session_id}/audio',
                '/api/v1/monitoring-sessions/{monitoring_session_id}/client-event',
                '/api/v1/monitoring-sessions/{monitoring_session_id}/events',
                '/api/v1/monitoring-sessions/{monitoring_session_id}/frame',
                '/api/v1/monitoring-sessions/{monitoring_session_id}/live-frame',
                '/api/v1/monitoring-sessions/{monitoring_session_id}/report',
                '/api/v1/monitoring-sessions/{monitoring_session_id}/reviews',
                '/api/v1/monitoring-sessions/{monitoring_session_id}/screen-recording',
                '/api/v1/monitoring-sessions/{monitoring_session_id}/stop',
                '/api/v1/participants/{participant_id}',
                '/api/v1/results/pending-finalization',
                '/api/v1/retention-policies',
                '/api/v1/retention-policies/evaluate',
                '/api/v1/retention-policies/{policy_id}',
                '/api/v1/retention-policies/{policy_id}/activate',
                '/api/v1/retention-policies/{policy_id}/approve',
                '/api/v1/retention-policies/{policy_id}/deactivate',
                '/api/v1/retention-policies/{policy_id}/evaluate',
                '/api/v1/retention-policies/{policy_id}/revoke',
                '/api/v1/users',
                '/api/v1/users/{user_id}',
            ]
        )


if __name__ == "__main__":
    unittest.main()
