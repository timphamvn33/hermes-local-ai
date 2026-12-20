import { useCallback, useEffect, useReducer, useRef } from "react";
import { api, followRun } from "../services/api";
import type { AgentTurn, ApprovalPrompt, RunEvent, Session, ToolStep, Turn } from "../types";
export type { ApprovalPrompt };

const STORAGE_KEY = "hermes-local.sessions.v1";
const uid = () => Math.random().toString(36).slice(2, 10) + Date.now().toString(36);

interface State {
  sessions: Session[];
  activeId: string;
}

type Action =
  | { type: "new" }
  | { type: "select"; id: string }
  | { type: "delete"; id: string }
  | { type: "send"; sessionId: string; user: Turn; agent: AgentTurn }
  | { type: "patch"; sessionId: string; turnId: string; fn: (t: AgentTurn) => AgentTurn }
  | { type: "hermesSession"; sessionId: string; hermesSessionId: string }
  | { type: "context"; sessionId: string; turnId: string; tokens: number };

const blank = (): Session => ({ id: uid(), title: "New chat", turns: [], updatedAt: Date.now() });

function load(): State {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (raw) {
      const sessions = (JSON.parse(raw) as Session[]).map((s) => ({
        ...s,
        // A run cannot be resumed after a reload; mark leftovers as interrupted.
        turns: s.turns.map((t) =>
          t.kind === "agent" && t.status === "running" ? { ...t, status: "interrupted" as const } : t,
        ),
      }));
      if (sessions.length) return { sessions, activeId: sessions[0].id };
    }
  } catch {
    /* storage unavailable or corrupt: start fresh */
  }
  const s = blank();
  return { sessions: [s], activeId: s.id };
}

function mapSession(state: State, id: string, fn: (s: Session) => Session): State {
  return { ...state, sessions: state.sessions.map((s) => (s.id === id ? fn(s) : s)) };
}

function reducer(state: State, a: Action): State {
  switch (a.type) {
    case "new": {
      const current = state.sessions.find((s) => s.id === state.activeId);
      if (current && current.turns.length === 0) return state;
      const s = blank();
      return { sessions: [s, ...state.sessions], activeId: s.id };
    }
    case "select":
      return { ...state, activeId: a.id };
    case "delete": {
      const sessions = state.sessions.filter((s) => s.id !== a.id);
      if (!sessions.length) sessions.push(blank());
      return { sessions, activeId: state.activeId === a.id ? sessions[0].id : state.activeId };
    }
    case "send":
      return mapSession(state, a.sessionId, (s) => ({
        ...s,
        title: s.turns.length === 0 && a.user.kind === "user" ? a.user.text.slice(0, 60) : s.title,
        turns: [...s.turns, a.user, a.agent],
        updatedAt: Date.now(),
      }));
    case "patch":
      return mapSession(state, a.sessionId, (s) => ({
        ...s,
        turns: s.turns.map((t) => (t.id === a.turnId && t.kind === "agent" ? a.fn(t) : t)),
        updatedAt: Date.now(),
      }));
    case "hermesSession":
      return mapSession(state, a.sessionId, (s) => ({ ...s, hermesSessionId: a.hermesSessionId }));
    case "context": {
      const s = state.sessions.find((x) => x.id === a.sessionId);
      const t = s?.turns.find((x) => x.id === a.turnId);
      if (!t || t.kind !== "agent" || (t.context ?? 0) >= a.tokens) return state; // only ever grows
      return mapSession(state, a.sessionId, (x) => ({
        ...x,
        turns: x.turns.map((y) => (y.id === a.turnId && y.kind === "agent" ? { ...y, context: a.tokens } : y)),
      }));
    }
  }
}

const str = (v: unknown) => (typeof v === "string" ? v : v == null ? "" : JSON.stringify(v));

/** Fold one Hermes run event into the agent turn it belongs to. */
export function applyEvent(t: AgentTurn, ev: RunEvent): AgentTurn {
  switch (ev.event) {
    case "message.delta":
      return { ...t, text: t.text + str(ev.delta) };
    case "reasoning.available":
      return { ...t, reasoning: t.reasoning + str(ev.text) };
    case "tool.started": {
      const step: ToolStep = {
        key: str(ev.tool_call_id) || `${ev.tool}-${t.tools.length}`,
        tool: str(ev.tool),
        preview: str(ev.preview),
        status: "running",
      };
      return { ...t, tools: [...t.tools, step] };
    }
    case "tool.completed": {
      const id = str(ev.tool_call_id);
      let idx = id ? t.tools.findIndex((s) => s.key === id) : -1;
      if (idx < 0) idx = t.tools.findIndex((s) => s.tool === ev.tool && s.status === "running");
      if (idx < 0) return t;
      const tools = t.tools.slice();
      tools[idx] = {
        ...tools[idx],
        status: ev.error ? "error" : "done",
        duration: typeof ev.duration === "number" ? ev.duration : undefined,
        result: str(ev.preview) || undefined,
      };
      return { ...t, tools };
    }
    case "approval.request": {
      const p: ApprovalPrompt = {
        requestId: str(ev.prompt_id) || str(ev.request_id) || undefined,
        generation: typeof ev.execution_generation === "number" ? ev.execution_generation : undefined,
        command: str(ev.command) || undefined,
        description: str(ev.description) || undefined,
        choices: Array.isArray(ev.choices) ? (ev.choices as string[]) : ["once", "deny"],
      };
      return { ...t, approvals: [...t.approvals, p] };
    }
    case "approval.responded":
      return {
        ...t,
        approvals: t.approvals.map((p) =>
          !p.answered && (!ev.request_id || p.requestId === ev.request_id) ? { ...p, answered: str(ev.choice) } : p,
        ),
      };
    case "approval.settled": {
      const id = str(ev.prompt_id) || str(ev.request_id);
      return {
        ...t,
        approvals: t.approvals.map((p) => (!id || p.requestId === id ? { ...p, settled: true } : p)),
      };
    }
    default: {
      const m = /^run\.(completed|failed|cancelled|interrupted)$/.exec(ev.event);
      if (!m) return t;
      const output = str(ev.output);
      return {
        ...t,
        status: m[1] as AgentTurn["status"],
        // Final output is authoritative (deltas can miss text produced around tool calls).
        text: output || t.text,
        usage: (ev.usage as AgentTurn["usage"]) ?? t.usage,
        error: ev.error ? str(ev.error) : t.error,
        endedAt: Date.now(),
      };
    }
  }
}

export function useSessions() {
  const [state, dispatch] = useReducer(reducer, undefined, load);
  const controllers = useRef(new Map<string, AbortController>());

  useEffect(() => {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(state.sessions.slice(0, 50)));
    } catch {
      /* best effort */
    }
  }, [state.sessions]);

  useEffect(() => () => controllers.current.forEach((c) => c.abort()), []);

  const active = state.sessions.find((s) => s.id === state.activeId) ?? state.sessions[0];

  const send = useCallback(async (session: Session, text: string) => {
    const agent: AgentTurn = {
      kind: "agent", id: uid(), status: "running", text: "", reasoning: "",
      tools: [], approvals: [], startedAt: Date.now(),
    };
    dispatch({ type: "send", sessionId: session.id, user: { kind: "user", id: uid(), text }, agent });
    const patch = (fn: (t: AgentTurn) => AgentTurn) =>
      dispatch({ type: "patch", sessionId: session.id, turnId: agent.id, fn });
    const ctrl = new AbortController();
    controllers.current.set(agent.id, ctrl);
    try {
      const run = await api.createRun(text, session.hermesSessionId);
      if (!session.hermesSessionId)
        dispatch({ type: "hermesSession", sessionId: session.id, hermesSessionId: run.session_id });
      patch((t) => ({ ...t, runId: run.run_id }));
      await followRun(run.run_id, (ev) => patch((t) => applyEvent(t, ev)), ctrl.signal);
    } catch (err) {
      patch((t) => ({ ...t, status: "failed", error: err instanceof Error ? err.message : String(err), endedAt: Date.now() }));
    } finally {
      controllers.current.delete(agent.id);
    }
  }, []);

  const stop = useCallback(async (t: AgentTurn) => {
    if (t.runId) await api.stopRun(t.runId).catch(() => undefined);
  }, []);

  const answer = useCallback(async (session: Session, t: AgentTurn, index: number, choice: string) => {
    const p = t.approvals[index];
    if (!t.runId || !p) return;
    await api.approve(t.runId, choice, p.requestId, p.generation);
    dispatch({
      type: "patch", sessionId: session.id, turnId: t.id,
      fn: (x) => ({ ...x, approvals: x.approvals.map((q, i) => (i === index ? { ...q, answered: choice } : q)) }),
    });
  }, []);

  return {
    sessions: state.sessions,
    active,
    send,
    stop,
    answer,
    noteContext: useCallback(
      (sessionId: string, turnId: string, tokens: number) => dispatch({ type: "context", sessionId, turnId, tokens }),
      [],
    ),
    newChat: () => dispatch({ type: "new" }),
    select: (id: string) => dispatch({ type: "select", id }),
    remove: (id: string) => dispatch({ type: "delete", id }),
  };
}
