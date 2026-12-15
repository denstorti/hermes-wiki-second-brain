// second-brain for OpenClaw: wiki_search / wiki_capture tools, auto-recall, and the wiki-* skills.
// All wiki logic lives in wiki.py; this file only calls scripts/brain_cli.py (standard-library
// Python, JSON in and out), so Hermes, Claude and OpenClaw share one implementation.
import { execFile } from "node:child_process";
import { dirname, resolve } from "node:path";
import { hostname } from "node:os";
import { fileURLToPath } from "node:url";

const PLUGIN_ROOT = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const CLI = resolve(PLUGIN_ROOT, "scripts", "brain_cli.py");
const MAX_SESSIONS = 256;

const FIRST_TURN_HINT =
  "<second-brain>The user's long-term memory is their 2nd Brain wiki. Check it (wiki_search, or the " +
  "wiki-query skill) before asking them something it may know; save lasting facts, decisions and dates " +
  'with wiki_capture, and always when they say "remember".</second-brain>';

const SEARCH_PARAMETERS = {
  type: "object",
  additionalProperties: false,
  properties: {
    query: { type: "string", description: "Keywords or a short question." },
    limit: { type: "integer", description: "Max sections to return (default 6, max 15)." },
  },
  required: ["query"],
};

const CAPTURE_PARAMETERS = {
  type: "object",
  additionalProperties: false,
  properties: {
    title: { type: "string", description: "A few words naming the note, e.g. 'Car service moved to March'." },
    note: {
      type: "string",
      description:
        "Self-contained markdown facts, one per bullet. Full dates with the year (and weekday for " +
        "events: 'Tue 15 Dec 2026'). Name people fully the first time. Say what changed if it updates " +
        "something earlier. Mark anything uncertain as 'not confirmed'.",
    },
    about: {
      type: "array",
      items: { type: "string" },
      description: "Optional: people, projects or topics it concerns.",
    },
    source: {
      type: "string",
      description: "Optional: where it came from, e.g. 'the user in chat' or 'email from the garage, 10 Dec 2026'.",
    },
  },
  required: ["title", "note"],
};

/** Run `brain_cli.py <command>` with `input` as JSON on stdin; always resolves to an object. */
export function runCli(python, wikiPath, command, input, signal) {
  const args = [CLI, command];
  if (wikiPath) args.push("--wiki-path", wikiPath);
  return new Promise((resolvePromise) => {
    const child = execFile(
      python,
      args,
      { timeout: 10_000, maxBuffer: 4 * 1024 * 1024, signal },
      (error, stdout) => {
        const text = String(stdout || "").trim();
        try {
          resolvePromise(JSON.parse(text));
        } catch {
          resolvePromise({ error: `second-brain ${command} failed: ${error ? error.message : "no output"}` });
        }
      },
    );
    child.stdin.on("error", () => {});
    child.stdin.end(JSON.stringify(input ?? {}));
  });
}

function toolResult(details) {
  return { content: [{ type: "text", text: JSON.stringify(details) }], details };
}

export default {
  id: "second-brain",
  name: "Second Brain",
  description: "2nd Brain wiki as long-term memory: tools, auto-recall and skills.",
  register(api) {
    const cfg = api.pluginConfig ?? {};
    const python = cfg.python || "python3";
    const wikiPath = cfg.wikiPath || "";
    const seen = new Map(); // session key -> excerpt keys already injected
    const greeted = new Set(); // session keys that already got the first-turn hint

    api.registerTool({
      name: "wiki_search",
      label: "Wiki search",
      description:
        "Search the user's long-term memory (2nd Brain wiki): people, family, health, home, finances, " +
        "interests, work, side projects, plans, past decisions and preferences. Use it before asking the " +
        "user something the wiki may already know, and before answering anything personal. Returns matching " +
        "wiki sections with file paths; read the full pages for detail. Keyword search: pass the words the " +
        "wiki would use (e.g. 'kcal protein macros', not 'what should I eat'). For a full researched answer, " +
        "use the wiki-query skill.",
      parameters: SEARCH_PARAMETERS,
      async execute(_id, params, signal) {
        return toolResult(await runCli(python, wikiPath, "search", params, signal));
      },
    });

    api.registerTool({
      name: "wiki_capture",
      label: "Wiki capture",
      description:
        "Save to the user's long-term memory (2nd Brain wiki). Call it when the user says 'remember…', " +
        "'save this', 'add to my wiki/brain', or when the conversation settles something worth knowing in " +
        "future sessions: a decision, a date or appointment, a plan, a preference, a status change, a new " +
        "person or project, a lesson learned. Skip chit-chat, guesses, anything already in the wiki " +
        "unchanged, and secrets (never save passwords, tokens or keys). The note lands in raw/inbox/ and the " +
        "scheduled ingest files it into the wiki; never edit wiki/ pages yourself for this. Tell the user " +
        "briefly what you saved.",
      parameters: CAPTURE_PARAMETERS,
      async execute(_id, params, signal) {
        const by = `OpenClaw on ${hostname().split(".")[0]}`;
        return toolResult(await runCli(python, wikiPath, "capture", { ...params, by }, signal));
      },
    });

    if (cfg.recall === false) return;

    api.on("before_prompt_build", async (event, ctx) => {
      try {
        // Heartbeat, cron and other non-user runs read the wiki themselves.
        if (ctx?.trigger && ctx.trigger !== "user" && !cfg.recallInAutomation) return undefined;
        const sessionKey = String(ctx?.sessionKey || ctx?.sessionId || "default");
        const parts = [];
        if (cfg.firstTurnHint !== false && !greeted.has(sessionKey)) {
          greeted.add(sessionKey);
          if (greeted.size > MAX_SESSIONS) greeted.delete(greeted.values().next().value);
          parts.push(FIRST_TURN_HINT);
        }
        const prompt = String(event?.currentUserMessage ?? event?.prompt ?? "");
        const exclude = [...(seen.get(sessionKey) ?? [])];
        const out = await runCli(python, wikiPath, "recall", {
          prompt,
          exclude,
          max_hits: cfg.recallMaxHits ?? 3,
          max_chars: cfg.recallMaxChars ?? 2400,
        });
        if (out?.context) {
          parts.push(out.context);
          const keys = new Set(exclude);
          for (const key of out.keys ?? []) keys.add(key);
          seen.delete(sessionKey);
          seen.set(sessionKey, keys);
          if (seen.size > MAX_SESSIONS) seen.delete(seen.keys().next().value);
        }
        return parts.length ? { prependContext: parts.join("\n\n") } : undefined;
      } catch (error) {
        api.logger?.warn?.(`second-brain recall failed: ${error?.message ?? error}`);
        return undefined; // recall must never break a turn
      }
    });
  },
};
