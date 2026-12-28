export type TransactionType = "income" | "expense";
export type GoalStatus = "active" | "completed" | "paused";
export type BudgetPeriod = "monthly" | "weekly";

export type Profile = {
  id: string;
  user_id: string;
  name: string | null;
  monthly_income: string | number | null;
  currency: string | null;
};

export type Expense = {
  id: string;
  transaction_type: TransactionType;
  amount: string | number;
  category: string;
  description: string | null;
  transaction_date: string;
  created_at: string;
};

export type Goal = {
  id: string;
  title: string;
  target_amount: string | number;
  current_amount: string | number;
  deadline: string | null;
  status: GoalStatus;
  created_at: string;
};

export type Budget = {
  id: string;
  category: string;
  budget_amount: string | number;
  period: BudgetPeriod;
  start_date: string;
  end_date: string;
  created_at: string;
};

export type Alert = {
  id: string;
  alert_type: string;
  title: string;
  message: string;
  is_read: boolean;
  created_at: string;
};

export type BudgetUsage = {
  budget_id: string;
  category: string;
  budget_amount: string | number;
  spent_amount: string | number;
  remaining_amount: string | number;
  usage_percent: string | number;
};

export type GoalProgress = {
  goal_id: string;
  title: string;
  target_amount: string | number;
  current_amount: string | number;
  progress_percent: string | number;
  deadline: string | null;
  status: GoalStatus;
};

export type DashboardSummary = {
  period_start: string;
  period_end: string;
  total_income: string | number;
  total_expenses: string | number;
  balance: string | number;
  budget_usage: BudgetUsage[];
  goal_progress: GoalProgress[];
};

