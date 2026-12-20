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

export interface UploadResult {
  file: string;
  ok: boolean;
  error?: string;
  document?: KnowledgeDoc & { duplicate: boolean };
}
