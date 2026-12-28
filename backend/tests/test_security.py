import unittest
from datetime import date
from decimal import Decimal
from unittest.mock import Mock, patch
from uuid import UUID, uuid4

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.auth import get_current_user
from app.database.connection import Base, get_db
from app.main import app
from app.services.agent_service import AgentServiceResponse
from app.models import (
    Alert,
    ApprovalRequest,
    Budget,
    Conversation,
    Expense,
    Goal,
    Message,
    Profile,
)
from app.services.dashboard_service import build_dashboard_summary


@compiles(JSONB, "sqlite")
def compile_jsonb_for_sqlite(type_, compiler, **kwargs):
    return "JSON"


class AuthenticationTests(unittest.TestCase):
    def setUp(self):
        app.dependency_overrides.clear()
        self.client = TestClient(app)

    def tearDown(self):
        app.dependency_overrides.clear()
        self.client.close()

    def test_protected_route_rejects_request_without_token(self):
        with patch("app.core.auth.httpx.get") as auth_request:
            response = self.client.get("/protected")

        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.headers.get("www-authenticate"), "Bearer")
        auth_request.assert_not_called()

    def test_core_api_reads_require_authentication(self):
        paths = (
            "/api/profile",
            "/api/expenses",
            "/api/goals",
            "/api/budgets",
            "/api/dashboard/summary",
        )
        with patch("app.core.auth.httpx.get") as auth_request:
            for path in paths:
                with self.subTest(path=path):
                    response = self.client.get(path)
                    self.assertEqual(response.status_code, 401)
        auth_request.assert_not_called()

    def test_chat_endpoint_requires_authentication(self):
        with patch("app.core.auth.httpx.get") as auth_request:
            response = self.client.post(
                "/api/chat",
                json={"conversation_id": str(uuid4()), "message": "Show my budget"},
            )
        self.assertEqual(response.status_code, 401)
        auth_request.assert_not_called()

    def test_invalid_and_expired_tokens_are_rejected_by_supabase(self):
        for token in ("invalid-test-token", "expired-test-token"):
            upstream = Mock(status_code=401)
            with self.subTest(token_kind=token.split("-")[0]), patch(
                "app.core.auth.httpx.get", return_value=upstream
            ):
                response = self.client.get(
                    "/protected",
                    headers={"Authorization": f"Bearer {token}"},
                )
            self.assertEqual(response.status_code, 401)

    def test_verified_token_returns_only_supabase_identity(self):
        user_id = uuid4()
        upstream = Mock(status_code=200)
        upstream.json.return_value = {
            "id": str(user_id),
            "email": "verified-test@example.invalid",
        }
        with patch("app.core.auth.httpx.get", return_value=upstream):
            response = self.client.get(
                "/protected",
                headers={"Authorization": "Bearer controlled-test-token"},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {
                "authenticated": True,
                "user": {"id": str(user_id), "email": "verified-test@example.invalid"},
            },
        )

    def test_auth_service_failure_returns_503(self):
        failure = httpx.ConnectError("controlled test failure")
        with patch("app.core.auth.httpx.get", side_effect=failure):
            response = self.client.get(
                "/protected",
                headers={"Authorization": "Bearer controlled-test-token"},
            )

        self.assertEqual(response.status_code, 503)

    def test_frontend_origin_can_send_authorization_header(self):
        response = self.client.options(
            "/protected",
            headers={
                "Origin": "http://localhost:3000",
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": "authorization",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers.get("access-control-allow-origin"), "http://localhost:3000")


class OwnershipTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(cls.engine)
        cls.Session = sessionmaker(bind=cls.engine, autoflush=False, autocommit=False)

    @classmethod
    def tearDownClass(cls):
        cls.engine.dispose()

    def setUp(self):
        app.dependency_overrides.clear()
        self.user_a = uuid4()
        self.user_b = uuid4()
        self.ids = {name: uuid4() for name in (
            "expense_a", "expense_b", "goal_a", "goal_b", "budget_a", "budget_b",
            "alert_a", "alert_b", "conversation_a", "conversation_b", "message_a",
            "message_b", "approval_a", "approval_b",
        )}
        self._seed_database()

        def override_current_user():
            return {"id": self.user_a, "email": "a@example.invalid"}

        def override_db():
            db = self.Session()
            try:
                yield db
            finally:
                db.close()

        app.dependency_overrides[get_current_user] = override_current_user
        app.dependency_overrides[get_db] = override_db
        self.client = TestClient(app)

    def tearDown(self):
        self.client.close()
        app.dependency_overrides.clear()
        with self.Session() as db:
            db.query(ApprovalRequest).delete()
            db.query(Message).delete()
            db.query(Conversation).delete()
            db.query(Alert).delete()
            db.query(Budget).delete()
            db.query(Goal).delete()
            db.query(Expense).delete()
            db.query(Profile).delete()
            db.commit()

    def _seed_database(self):
        with self.Session() as db:
            db.add_all(
                [
                    Profile(user_id=self.user_a, name="User A", monthly_income=Decimal("1"), currency="INR"),
                    Profile(user_id=self.user_b, name="User B", monthly_income=Decimal("2"), currency="USD"),
                    Expense(id=self.ids["expense_a"], user_id=self.user_a, transaction_type="expense", amount=Decimal("12"), category="food", transaction_date=date(2026, 1, 1)),
                    Expense(id=self.ids["expense_b"], user_id=self.user_b, transaction_type="expense", amount=Decimal("99"), category="rent", transaction_date=date(2026, 1, 2)),
                    Goal(id=self.ids["goal_a"], user_id=self.user_a, title="A goal", target_amount=Decimal("100"), current_amount=Decimal("10"), status="active"),
                    Goal(id=self.ids["goal_b"], user_id=self.user_b, title="B goal", target_amount=Decimal("200"), current_amount=Decimal("20"), status="active"),
                    Budget(id=self.ids["budget_a"], user_id=self.user_a, category="food", budget_amount=Decimal("50"), period="monthly", start_date=date(2026, 1, 1), end_date=date(2026, 1, 31)),
                    Budget(id=self.ids["budget_b"], user_id=self.user_b, category="travel", budget_amount=Decimal("80"), period="monthly", start_date=date(2026, 1, 1), end_date=date(2026, 1, 31)),
                    Alert(id=self.ids["alert_a"], user_id=self.user_a, alert_type="overspending", title="A alert", message="A"),
                    Alert(id=self.ids["alert_b"], user_id=self.user_b, alert_type="overspending", title="B alert", message="B"),
                    Conversation(id=self.ids["conversation_a"], user_id=self.user_a, title="A chat", status="active"),
                    Conversation(id=self.ids["conversation_b"], user_id=self.user_b, title="B chat", status="active"),
                    Message(id=self.ids["message_a"], conversation_id=self.ids["conversation_a"], user_id=self.user_a, role="user", content="A message"),
                    Message(id=self.ids["message_b"], conversation_id=self.ids["conversation_b"], user_id=self.user_b, role="user", content="B message"),
                    ApprovalRequest(id=self.ids["approval_a"], user_id=self.user_a, conversation_id=self.ids["conversation_a"], action_type="test", proposal_data={"amount": 10}),
                    ApprovalRequest(id=self.ids["approval_b"], user_id=self.user_b, conversation_id=self.ids["conversation_b"], action_type="test", proposal_data={"amount": 20}),
                ]
            )
            db.commit()

    def test_user_can_read_only_their_own_records(self):
        self.assertEqual(self.client.get("/profiles/me").json()["user_id"], str(self.user_a))
        expected = {
            "/expenses": str(self.ids["expense_a"]),
            "/goals": str(self.ids["goal_a"]),
            "/budgets": str(self.ids["budget_a"]),
            "/alerts": str(self.ids["alert_a"]),
            "/conversations": str(self.ids["conversation_a"]),
            "/approval-requests": str(self.ids["approval_a"]),
        }
        for path, own_id in expected.items():
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertEqual([record["id"] for record in response.json()], [own_id])

        self.assertEqual(
            self.client.get(f"/conversations/{self.ids['conversation_a']}/messages").json()[0]["id"],
            str(self.ids["message_a"]),
        )

    def test_foreign_records_cannot_be_read_updated_or_deleted(self):
        other_ids = {
            "expenses": self.ids["expense_b"],
            "goals": self.ids["goal_b"],
            "budgets": self.ids["budget_b"],
            "conversations": self.ids["conversation_b"],
        }
        for collection, record_id in other_ids.items():
            with self.subTest(collection=collection):
                self.assertEqual(self.client.get(f"/{collection}/{record_id}").status_code, 404)
                self.assertEqual(self.client.patch(f"/{collection}/{record_id}", json={}).status_code, 404)
                self.assertEqual(self.client.delete(f"/{collection}/{record_id}").status_code, 404)

        self.assertEqual(self.client.patch(f"/alerts/{self.ids['alert_b']}", json={"is_read": True}).status_code, 404)
        self.assertEqual(self.client.delete(f"/alerts/{self.ids['alert_b']}").status_code, 404)
        self.assertEqual(self.client.patch(f"/approval-requests/{self.ids['approval_b']}", json={"status": "approved"}).status_code, 404)
        self.assertEqual(self.client.get(f"/conversations/{self.ids['conversation_b']}/messages").status_code, 404)

    def test_create_assigns_verified_owner_and_rejects_body_user_id(self):
        response = self.client.post(
            "/expenses",
            json={
                "transaction_type": "expense",
                "amount": "4.50",
                "category": "food",
                "transaction_date": "2026-02-01",
            },
        )
        self.assertEqual(response.status_code, 201)
        created_id = UUID(response.json()["id"])
        with self.Session() as db:
            created = db.query(Expense).filter(Expense.id == created_id).one()
            self.assertEqual(created.user_id, self.user_a)

        forged = self.client.post(
            "/expenses",
            json={
                "user_id": str(self.user_b),
                "transaction_type": "expense",
                "amount": "1.00",
                "category": "food",
                "transaction_date": "2026-02-01",
            },
        )
        self.assertEqual(forged.status_code, 422)

    def test_second_user_sees_their_own_rows(self):
        app.dependency_overrides[get_current_user] = lambda: {"id": self.user_b, "email": "b@example.invalid"}
        response = self.client.get("/expenses")
        self.assertEqual(response.status_code, 200)
        self.assertEqual([record["id"] for record in response.json()], [str(self.ids["expense_b"])])
        self.assertEqual(self.client.get(f"/expenses/{self.ids['expense_a']}").status_code, 404)

    def test_documented_api_paths_and_put_update(self):
        self.assertEqual(self.client.get("/api/profile").status_code, 200)
        self.assertEqual(self.client.get("/api/expenses").json()[0]["id"], str(self.ids["expense_a"]))
        self.assertEqual(self.client.get("/api/goals").json()[0]["id"], str(self.ids["goal_a"]))
        self.assertEqual(self.client.get("/api/budgets").json()[0]["id"], str(self.ids["budget_a"]))

        update = self.client.put(
            f"/api/expenses/{self.ids['expense_a']}",
            json={"amount": "15.00", "category": "food", "transaction_type": "expense", "transaction_date": "2026-01-01"},
        )
        self.assertEqual(update.status_code, 200)
        self.assertEqual(update.json()["amount"], "15.00")

        created_expense = self.client.post(
            "/api/expenses",
            json={"transaction_type": "income", "amount": "500.00", "category": "salary", "transaction_date": "2026-01-10"},
        )
        self.assertEqual(created_expense.status_code, 201)
        expense_id = created_expense.json()["id"]
        self.assertEqual(self.client.get(f"/api/expenses/{expense_id}").status_code, 200)
        self.assertEqual(self.client.delete(f"/api/expenses/{expense_id}").status_code, 204)

        created_goal = self.client.post(
            "/api/goals",
            json={"title": "Emergency fund", "target_amount": "1000.00", "current_amount": "100.00"},
        )
        self.assertEqual(created_goal.status_code, 201)
        goal_id = created_goal.json()["id"]
        self.assertEqual(self.client.put(f"/api/goals/{goal_id}", json={"current_amount": "150.00"}).status_code, 200)
        self.assertEqual(self.client.get(f"/api/goals/{goal_id}").json()["current_amount"], "150.00")
        self.assertEqual(self.client.delete(f"/api/goals/{goal_id}").status_code, 204)

        created_budget = self.client.post(
            "/api/budgets",
            json={"category": "food", "budget_amount": "200.00", "period": "monthly", "start_date": "2026-01-01", "end_date": "2026-01-31"},
        )
        self.assertEqual(created_budget.status_code, 201)
        budget_id = created_budget.json()["id"]
        self.assertEqual(self.client.put(f"/api/budgets/{budget_id}", json={"budget_amount": "250.00"}).status_code, 200)
        self.assertEqual(self.client.get(f"/api/budgets/{budget_id}").json()["budget_amount"], "250.00")
        self.assertEqual(self.client.delete(f"/api/budgets/{budget_id}").status_code, 204)

        profile = self.client.put("/api/profile", json={"name": "Updated A", "monthly_income": "1200", "currency": "usd"})
        self.assertEqual(profile.status_code, 200)
        self.assertEqual(profile.json()["currency"], "USD")

        dashboard = self.client.get("/api/dashboard/summary")
        self.assertEqual(dashboard.status_code, 200)
        self.assertIn("budget_usage", dashboard.json())
        self.assertIn("goal_progress", dashboard.json())

    def test_dashboard_summary_aggregates_only_authenticated_users_records(self):
        with self.Session() as db:
            summary = build_dashboard_summary(db, self.user_a, today=date(2026, 1, 15))

        self.assertEqual(summary["total_income"], Decimal("0.00"))
        self.assertEqual(summary["total_expenses"], Decimal("12.00"))
        self.assertEqual(summary["balance"], Decimal("-12.00"))
        self.assertEqual(len(summary["budget_usage"]), 1)
        self.assertEqual(summary["budget_usage"][0]["spent_amount"], Decimal("12.00"))
        self.assertEqual(summary["goal_progress"][0]["title"], "A goal")

    def test_chat_uses_authenticated_owner_and_persists_both_messages(self):
        service = Mock()
        service.handle_message.return_value = AgentServiceResponse(
            conversation_id=str(self.ids["conversation_a"]),
            user_id=str(self.user_a),
            final_response="I can help review your spending.",
            workflow_status="completed",
        )
        with patch("app.api.routes.chat.create_agent_service", return_value=service) as factory:
            response = self.client.post(
                "/api/chat",
                json={"conversation_id": str(self.ids["conversation_a"]), "message": "Review my spending"},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["final_response"], "I can help review your spending.")
        factory.assert_called_once()
        service.handle_message.assert_called_once_with(
            user_id=str(self.user_a),
            conversation_id=str(self.ids["conversation_a"]),
            message="Review my spending",
        )
        with self.Session() as db:
            messages = (
                db.query(Message)
                .filter(Message.conversation_id == self.ids["conversation_a"])
                .order_by(Message.created_at.asc())
                .all()
            )
        self.assertEqual([(message.role, message.content) for message in messages], [
            ("user", "A message"),
            ("user", "Review my spending"),
            ("assistant", "I can help review your spending."),
        ])

    def test_chat_rejects_foreign_conversation_before_calling_agent(self):
        with patch("app.api.routes.chat.create_agent_service") as factory:
            response = self.client.post(
                "/api/chat",
                json={"conversation_id": str(self.ids["conversation_b"]), "message": "Read this conversation"},
            )
        self.assertEqual(response.status_code, 404)
        factory.assert_not_called()

    def test_chat_does_not_accept_frontend_user_id(self):
        response = self.client.post(
            "/api/chat",
            json={
                "conversation_id": str(self.ids["conversation_a"]),
                "message": "Review my finances",
                "user_id": str(self.user_b),
            },
        )
        self.assertEqual(response.status_code, 422)

    def test_unmatched_approved_handoff_is_rejected(self):
        with self.Session() as db:
            db.query(ApprovalRequest).filter(ApprovalRequest.user_id == self.user_a).delete()
            db.commit()
        service = Mock()
        service.handle_message.return_value = AgentServiceResponse(
            conversation_id=str(self.ids["conversation_a"]),
            user_id=str(self.user_a),
            final_response="Your goal was created.",
            workflow_status="completed",
            save_handoff={
                "action_type": "create_goal",
                "data": {"title": "Bike", "target_amount": "1000"},
                "user_id": str(self.user_a),
                "conversation_id": str(self.ids["conversation_a"]),
            },
            dashboard_events=[{"event": "goal_created"}],
        )
        with patch("app.api.routes.chat.create_agent_service", return_value=service):
            response = self.client.post(
                "/api/chat",
                json={"conversation_id": str(self.ids["conversation_a"]), "message": "approve"},
            )

        # A graph handoff must match an immutable proposal stored before the
        # approval; otherwise the backend must not write any financial record.
        self.assertEqual(response.status_code, 409)


if __name__ == "__main__":
    unittest.main()
