import unittest
from datetime import date
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database.connection import Base
from app.models import Budget, Expense, Goal, Profile
from app.repositories import SqlAlchemyFinancialRepository
from app.services.agent_runtime import create_agent_service


@compiles(JSONB, "sqlite")
def compile_jsonb_for_sqlite(type_, compiler, **kwargs):
    return "JSON"


class FinancialRepositoryTests(unittest.TestCase):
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
        self.user_a = uuid4()
        self.user_b = uuid4()
        self.db = self.Session()
        self.db.info["auth_user_id"] = self.user_a
        self.repo = SqlAlchemyFinancialRepository(self.db, self.user_a)
        self.expense_a_food = uuid4()
        self.expense_a_rent = uuid4()
        self.expense_a_feb = uuid4()
        self.expense_b_food = uuid4()
        self._seed()

    def tearDown(self):
        self.db.query(Budget).delete()
        self.db.query(Goal).delete()
        self.db.query(Expense).delete()
        self.db.query(Profile).delete()
        self.db.commit()
        self.db.close()

    def _seed(self):
        self.db.add_all(
            [
                Profile(user_id=self.user_a, name="User A", monthly_income=Decimal("50000.00"), currency="INR"),
                Profile(user_id=self.user_b, name="User B", monthly_income=Decimal("90000.00"), currency="USD"),
                Expense(id=self.expense_a_food, user_id=self.user_a, transaction_type="expense", amount=Decimal("125.50"), category="Food", description="Groceries", transaction_date=date(2026, 1, 30)),
                Expense(id=self.expense_a_rent, user_id=self.user_a, transaction_type="expense", amount=Decimal("1000.00"), category="Rent", description="January rent", transaction_date=date(2026, 1, 10)),
                Expense(id=self.expense_a_feb, user_id=self.user_a, transaction_type="expense", amount=Decimal("75.00"), category="food", description="Lunch", transaction_date=date(2026, 2, 1)),
                Expense(id=self.expense_b_food, user_id=self.user_b, transaction_type="expense", amount=Decimal("9999.00"), category="Food", description="Private record", transaction_date=date(2026, 1, 31)),
                Goal(user_id=self.user_a, title="Emergency fund", target_amount=Decimal("1000.00"), current_amount=Decimal("250.00"), status="active"),
                Goal(user_id=self.user_a, title="Trip", target_amount=Decimal("500.00"), current_amount=Decimal("40.00"), status="paused"),
                Goal(user_id=self.user_b, title="Private goal", target_amount=Decimal("4000.00"), current_amount=Decimal("0.00"), status="active"),
                Budget(user_id=self.user_a, category="Food", budget_amount=Decimal("500.00"), period="monthly", start_date=date(2026, 1, 1), end_date=date(2026, 1, 31)),
                Budget(user_id=self.user_b, category="Food", budget_amount=Decimal("900.00"), period="monthly", start_date=date(2026, 1, 1), end_date=date(2026, 1, 31)),
            ]
        )
        self.db.commit()

    def test_profile_is_a_plain_serialized_dictionary(self):
        profile = self.repo.get_profile(str(self.user_a))
        self.assertIsNotNone(profile)
        assert profile is not None
        self.assertEqual(profile["user_id"], str(self.user_a))
        self.assertEqual(profile["monthly_income"], "50000.00")
        self.assertEqual(profile["created_at"].__class__, str)

    def test_missing_profile_returns_none(self):
        user_without_profile = uuid4()
        self.db.info["auth_user_id"] = user_without_profile
        repository = SqlAlchemyFinancialRepository(self.db, user_without_profile)
        self.assertIsNone(repository.get_profile(str(user_without_profile)))

    def test_repository_cannot_be_rebound_to_another_user(self):
        with self.assertRaises(PermissionError):
            self.repo.get_expenses(str(self.user_b))
        self.assertEqual(len(self.repo.get_expenses(str(self.user_a))), 3)

    def test_constructor_requires_matching_authenticated_session(self):
        with self.assertRaises(ValueError):
            SqlAlchemyFinancialRepository(self.db, self.user_b)

        unauthenticated_session = self.Session()
        try:
            with self.assertRaises(ValueError):
                SqlAlchemyFinancialRepository(unauthenticated_session, self.user_a)
        finally:
            unauthenticated_session.close()

    def test_agent_service_factory_injects_bound_repository_and_shared_checkpointer(self):
        shared_checkpointer = object()
        with patch("app.services.agent_runtime.get_shared_checkpointer", return_value=shared_checkpointer):
            service = create_agent_service(self.db, self.user_a)

        self.assertIsInstance(service._repository, SqlAlchemyFinancialRepository)
        self.assertIs(service._checkpointer, shared_checkpointer)
        self.assertEqual(service._repository.get_profile(str(self.user_a))["name"], "User A")
        with self.assertRaises(PermissionError):
            service._repository.get_profile(str(self.user_b))

    def test_expense_filters_month_date_range_category_and_limit(self):
        january_food = self.repo.get_expenses(str(self.user_a), period="2026-01", category="fOoD")
        self.assertEqual([item["id"] for item in january_food], [str(self.expense_a_food)])
        self.assertEqual(january_food[0]["amount"], "125.50")
        date_range = self.repo.get_expenses(
            str(self.user_a), period_start="2026-01-10", period_end="2026-01-30", limit=1
        )
        self.assertEqual(len(date_range), 1)
        self.assertEqual(date_range[0]["id"], str(self.expense_a_food))

    def test_expense_lookup_checks_owner_and_handles_invalid_ids(self):
        self.assertEqual(self.repo.get_expense_by_id(str(self.user_a), str(self.expense_a_food))["description"], "Groceries")
        self.assertIsNone(self.repo.get_expense_by_id(str(self.user_a), str(self.expense_b_food)))
        self.assertIsNone(self.repo.get_expense_by_id(str(self.user_a), "not-a-uuid"))

    def test_budgets_and_goals_are_owner_scoped_and_period_filtered(self):
        month_budgets = self.repo.get_budgets(str(self.user_a), period="2026-01")
        self.assertEqual(len(month_budgets), 1)
        self.assertEqual(month_budgets[0]["user_id"], str(self.user_a))
        self.assertEqual(len(self.repo.get_budgets(str(self.user_a), period="monthly")), 1)

        active_goals = self.repo.get_goals(str(self.user_a), status="ACTIVE")
        self.assertEqual([goal["title"] for goal in active_goals], ["Emergency fund"])
        self.assertEqual(len(self.repo.get_goals(str(self.user_a))), 2)

    def test_invalid_filters_are_rejected(self):
        with self.assertRaises(ValueError):
            self.repo.get_expenses(str(self.user_a), period="January 2026")
        with self.assertRaises(ValueError):
            self.repo.get_expenses(str(self.user_a), period_start="2026-02-01", period_end="2026-01-01")
        with self.assertRaises(ValueError):
            self.repo.get_goals(str(self.user_a), status="unknown")


if __name__ == "__main__":
    unittest.main()

