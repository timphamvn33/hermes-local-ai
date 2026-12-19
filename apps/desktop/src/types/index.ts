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

export interface Health {
  backend: { ok: boolean };
  hermes: { ok: boolean; version?: string; error?: string };
  model_server: { url: string | null; running: boolean };
}
