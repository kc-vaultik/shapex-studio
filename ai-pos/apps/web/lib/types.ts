export type Alert = { level: "watch" | "critical" | string; code: string; message: string };

export type BudgetSlice = { cap: string; committed: string; reserved: string; remaining: string };

export type Metric = {
  id: string;
  metric: string;
  value: string;
  unit: string;
  source: string;
  method: string;
  confidence: string;
  fetched_at: string;
  freshness: "fresh" | "aging" | "stale" | string;
};

export type VentureCard = {
  id: string;
  slug: string | null;
  name: string;
  venture_type: string;
  bucket: string | null;
  stage: string;
  status: string;
  cadence: string;
  loops: boolean;
  repo_url: string | null;
  priority: number;
  thesis: string;
  health: "ok" | "watch" | "critical" | string;
  budgets: Record<string, BudgetSlice>;
  next_kill: { threshold: string; deadline: string; owner_role: string; days_remaining: string } | null;
  metrics: Metric[];
  alerts: Alert[];
  pending_approvals: number;
};

export type WorkRow = {
  id: string;
  objective: string;
  status: string;
  proposed_action: string;
  handoff_status: string | null;
  handoff_name: string | null;
  receipt: boolean;
  receipt_acknowledged: boolean;
  trace_id: string | null;
};

export type AgentRun = {
  id: string;
  agent_name: string;
  trace_id: string | null;
  trace_url: string | null;
  output: { pass?: boolean; brief?: string } | null;
  created_at: string;
};

export type KillRow = {
  id: string;
  threshold: string;
  measurement: { method: string; ledger_selector: string };
  deadline: string;
  owner_role: string;
  status: string;
  days_remaining: string;
};

export type Unit = VentureCard & {
  kill_criteria: KillRow[];
  work_items: WorkRow[];
  agent_runs: AgentRun[];
  ledger: Metric[];
  directives: { id: string; text: string; created_at: string }[];
  legal_proposals: string[];
  goal_draft: { text: string; proposed: boolean } | null;
  connectors: { connector: string; status: string; detail: string; fact_count: number; created_at: string }[];
};

export type Approval = {
  id: string;
  work_item_id: string;
  venture_id: string;
  venture_name: string;
  venture_stage: string;
  objective: string;
  action_class: string;
  args: Record<string, unknown>;
  status: string;
  timeout_at: string;
  created_at: string;
};

export type Ops = {
  workflows: {
    id: string;
    venture_id: string;
    venture_name: string;
    status: string;
    objective: string;
    proposed_action: string;
    updated_at: string | null;
  }[];
  cost_by_venture: { venture_id: string | null; venture_name: string; usd: string; input_tokens: number; output_tokens: number }[];
  cost_by_model: { model: string; usd: string; input_tokens: number; output_tokens: number }[];
  denials: AuditRow[];
  audit: AuditRow[];
};

export type AuditRow = {
  id: string;
  kind: string;
  actor: string;
  venture_id: string | null;
  venture_name: string;
  payload: Record<string, unknown>;
  created_at: string;
};
