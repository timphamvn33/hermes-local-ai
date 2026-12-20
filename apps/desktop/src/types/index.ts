/** Wire events from the Hermes Runs API (passed through by the backend). */
export interface RunEvent {
  event: string;
  run_id: string;
  seq?: number;
  timestamp?: number;
  [key: string]: unknown;
}

export type RunStatus = "running" | "completed" | "failed" | "cancelled" | "interrupted";

export interface ToolStep {
  key: string;
  tool: string;
  preview: string;
  status: "running" | "done" | "error";
  duration?: number;
  result?: string;
}

export interface ApprovalPrompt {
  requestId?: string; // Hermes event prompt_id (or request_id on legacy runs)
  generation?: number; // execution_generation, required to answer
  command?: string;
  description?: string;
  choices: string[];
  answered?: string;
  settled?: boolean; // closed by Hermes (answered elsewhere or timed out)
}

export interface Usage {
  input_tokens?: number;
  output_tokens?: number;
  total_tokens?: number;
}

export interface UserTurn {
  kind: "user";
  id: string;
  text: string;
}

export interface AgentTurn {
  kind: "agent";
  id: string;
  runId?: string;
  status: RunStatus;
  text: string;
  reasoning: string;
  tools: ToolStep[];
  approvals: ApprovalPrompt[];
  usage?: Usage;
  /** Peak tokens in the model's context window during this turn (from llama-server slots). */
  context?: number;
  error?: string;
  startedAt: number;
  endedAt?: number;
}

export type Turn = UserTurn | AgentTurn;

export interface Session {
  id: string; // local id
  hermesSessionId?: string; // first run_id; continues the conversation in Hermes
  title: string;
  turns: Turn[];
  updatedAt: number;
}

export interface Warmup {
  state: "idle" | "waiting" | "warming" | "ready" | "failed";
  prompt_tokens: number | null;
  seconds: number | null;
  error: string | null;
  updated_at: number | null;
}

export interface Health {
  backend: { ok: boolean };
  hermes: { ok: boolean; version?: string; error?: string };
  model_server: { url: string | null; running: boolean };
  warmup?: Warmup;
}

export interface Toolset {
  name: string;
  label: string;
  description: string;
  enabled: boolean;
  configured: boolean;
  tools: string[];
}

export interface McpServer {
  name: string;
  transport: string | null;
  enabled: boolean;
  source: "uploaded" | "app" | "hermes";
}

export interface Skill {
  name: string;
  description: string;
  category: string | null;
  enabled: boolean;
  essential: boolean;
  source: "uploaded" | "hermes";
}

export interface KnowledgeDoc {
  id: number;
  name: string;
  kind: string;
  size: number;
  pages: number | null;
  chunks: number;
  created_at: number;
}

export interface KnowledgeHit {
  doc_id: number;
  doc: string;
  page: number | null;
  text: string;
  score: number;
}

export interface Telemetry {
  model: { loaded: boolean; name: string | null; error: string | null };
  context: {
    n_ctx: number | null;
    used: number | null;
    updated_at: number | null;
    peak: number | null; // highest fill since the `since` query time
    compression: { enabled: boolean; threshold: number; at_tokens: number | null };
  };
  speed: {
    phase: "idle" | "prompt" | "generating";
    current: number | null; // live while generating, else the last reply's speed
    live: number | null;
    last: number | null;
    min: number | null;
    max: number | null;
    avg: number | null;
    samples: number;
    prompt: number | null; // prompt-processing tokens/s
  };
  gpu:
    | { available: false }
    | {
        available: true;
        name: string;
        used_mb: number;
        total_mb: number;
        util: number;
        pct: number;
        peak_mb: number | null;
        level: "ok" | "high" | "critical";
      };
}

export interface AccountService {
  id: "github" | "gmail" | "youtube" | "facebook";
  label: string;
  home_url: string;
  enabled: boolean;
  mode: "ask" | "bypass";
  logged_in: boolean | null | undefined;
  login_checked: boolean;
}

export interface Accounts {
  ready: boolean;
  issues: string[];
  profile_dir: string;
  browser_open: boolean;
  services: AccountService[];
}

export interface UploadResult {
  file: string;
  ok: boolean;
  error?: string;
  document?: KnowledgeDoc & { duplicate: boolean };
}
