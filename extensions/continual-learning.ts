/**
 * continual-learning — omp's stop hook for the `continual-learning` skill,
 * with the cadence logic of Cursor's plugin of the same name.
 *
 * Learned memory belongs to the repository, not to one checkout: every linked
 * git worktree resolves to the primary checkout (`<root>` below), so all
 * worktrees share one memory, one cadence and one run lock. A worktree is
 * disposable and `AGENTS.md.local` is gitignored, so memory written into a
 * worktree would die with it and never reach the other checkouts.
 *
 * State lives outside the repository, in `<state>` =
 * ~/.local/state/continual-learning/<slug>/ ($XDG_STATE_HOME moves it), where
 * <slug> is `<root>` with every character that is not a letter or digit turned
 * into "-", then "-" and the first 8 hex digits of the path's SHA-1, so two
 * paths never share a folder. The skill's continual_learning.py computes the
 * same folder; keep the two in step.
 *
 *   cadence state:  <state>/continual-learning.json
 *   transcript idx: <state>/continual-learning-omp-index.json
 *   run lock:       <state>/continual-learning-omp.lock (held by the skill's script)
 *   output:         <root>/AGENTS.md.local  ("Learned User Preferences" / "Learned Workspace Facts")
 *
 * When the cadence fires, the `session_stop` hook continues the session with a
 * followup asking the agent to run the `continual-learning` skill, which mines
 * BOTH Cursor and omp transcripts of every worktree. The skill's script owns
 * the index and the run lock; this hook only decides when to ask.
 *
 * Concurrency: sessions in several worktrees stop at the same time. The cadence
 * file is read, decided on and rewritten under a short claim lock, so one stop
 * wins the trigger and the others see its `lastRunAtMs`.
 *
 * Env overrides (same names as the Cursor plugin):
 *   CONTINUAL_LEARNING_MIN_TURNS / CONTINUAL_LEARNING_MIN_MINUTES
 *   CONTINUAL_LEARNING_TRIAL_MODE / _TRIAL_MIN_TURNS / _TRIAL_MIN_MINUTES /
 *   _TRIAL_DURATION_MINUTES   (legacy CONTINUOUS_LEARNING_* also honored)
 *
 * Derived from the stop hook of Cursor's continual-learning plugin
 * (https://github.com/cursor/plugins), Copyright (c) 2026 Cursor, MIT License:
 * the cadence logic, state format, defaults and variable names are theirs.
 * Their license is reproduced in THIRD_PARTY_NOTICES.md at the repository root.
 */

import { spawnSync } from "node:child_process";
import { createHash } from "node:crypto";
import {
	closeSync,
	existsSync,
	mkdirSync,
	openSync,
	readFileSync,
	realpathSync,
	renameSync,
	statSync,
	unlinkSync,
	writeFileSync,
} from "node:fs";
import { homedir, tmpdir } from "node:os";
import { dirname, resolve } from "node:path";

const DEFAULT_MIN_TURNS = 10;
const DEFAULT_MIN_MINUTES = 120;
const TRIAL_DEFAULT_MIN_TURNS = 3;
const TRIAL_DEFAULT_MIN_MINUTES = 15;
const TRIAL_DEFAULT_DURATION_MINUTES = 24 * 60;

/**
 * True for a folder inside the system's temporary directories. Work there is
 * throwaway: nothing learned from it is worth keeping, and no memory file
 * left there would be read again.
 */
function isThrowaway(root: string): boolean {
	const real = (path: string): string => {
		try {
			return realpathSync(path);
		} catch {
			return path;
		}
	};
	const here = real(root);
	// /var/folders is where macOS keeps each user's temporary folder; it is named
	// here because a process started without TMPDIR does not report it.
	return [tmpdir(), "/tmp", "/var/tmp", "/var/folders"].some(temp => {
		const base = real(temp);
		return here === base || here.startsWith(`${base}/`);
	});
}

/** The state folder of the repository whose primary checkout is `root`. */
function stateDir(root: string): string {
	let real = root;
	try {
		real = realpathSync(root);
	} catch {
		// the path vanished: its name still identifies it
	}
	const home = process.env.XDG_STATE_HOME || resolve(homedir(), ".local", "state");
	const hash = createHash("sha1").update(real).digest("hex").slice(0, 8);
	return resolve(home, "continual-learning", `${real.replace(/[^A-Za-z0-9]/gu, "-")}-${hash}`);
}

/** Keep in step with LOCK_TTL_SECONDS in the skill's continual_learning.py. */
const RUN_LOCK_TTL_MS = 45 * 60_000;
/** The claim lock guards a few file operations; older than this, its holder died. */
const CLAIM_LOCK_STALE_MS = 10_000;
const CLAIM_LOCK_WAIT_MS = 300;

interface ContinualLearningState {
	version: 1;
	lastRunAtMs: number;
	turnsSinceLastRun: number;
	lastTranscriptMtimeMs: number | null;
	lastProcessedGenerationId: string | null;
	trialStartedAtMs: number | null;
}

/** Minimal structural slice of omp's ExtensionContext used by this hook. */
interface StopContext {
	cwd?: string;
	sessionManager?: { getSessionFile?: () => string | null | undefined };
	ui?: { notify?: (message: string, level?: string) => void };
}

/** Minimal structural slice of omp's ExtensionAPI used by this extension. */
interface ContinualLearningPi {
	setLabel?: (label: string) => void;
	on: (event: string, handler: (event: unknown, ctx: StopContext) => unknown) => void;
	registerCommand?: (
		name: string,
		spec: { description: string; handler: (args: unknown, ctx: StopContext) => unknown },
	) => void;
	sendUserMessage: (content: string, options?: { deliverAs?: string }) => Promise<void> | void;
}

const memoryRoots = new Map<string, string>();

/**
 * The checkout that holds the learned memory for `cwd`: the repository's
 * primary checkout, also when `cwd` is inside a linked worktree. Outside git,
 * or under a bare primary (no working tree to hold the file), `cwd` itself.
 */
function memoryRoot(cwd: string): string {
	const cached = memoryRoots.get(cwd);
	if (cached) return cached;
	let root = cwd;
	try {
		const listing = spawnSync("git", ["-C", cwd, "worktree", "list", "--porcelain"], { encoding: "utf-8" });
		if (listing.status === 0) {
			const lines = listing.stdout.split("\n");
			const first = lines.findIndex(line => line.startsWith("worktree "));
			const end = lines.indexOf("", first);
			const bare = first >= 0 && lines.slice(first, end < 0 ? undefined : end).includes("bare");
			if (first >= 0 && !bare) root = realpathSync(lines[first].slice("worktree ".length));
		}
	} catch {
		// git missing or the path vanished: the cwd is the best root there is
	}
	memoryRoots.set(cwd, root);
	if (!isThrowaway(root)) rememberWorkspace(root, cwd);
	return root;
}

/**
 * Leaves a marker naming this session's directory in the repository's state folder, so
 * the skill's script mines its transcripts even when the worktree is removed
 * before any learning run saw it. One file per directory, created exclusively:
 * no lock is needed and a second session's attempt is a no-op.
 */
function rememberWorkspace(root: string, cwd: string): void {
	try {
		const workspace = realpathSync(cwd);
		if (workspace === root) return;
		const directory = resolve(stateDir(root), "continual-learning-omp-workspaces");
		mkdirSync(directory, { recursive: true });
		const name = createHash("sha1").update(workspace).digest("hex");
		writeFileSync(resolve(directory, name), `${workspace}\n`, { encoding: "utf-8", flag: "wx" });
	} catch {
		// already recorded, or unwritable: the next learning run still registers live worktrees
	}
}

function followupMessage(cwd: string, root: string): string {
	return (
		`Run the \`continual-learning\` skill now for workspace \`${cwd}\`. Delegate the full memory update flow to a ` +
		`\`task\` subagent, exactly as the skill describes. The learned memory is shared by every worktree of this ` +
		`repository and lives in the primary checkout: \`${resolve(root, "AGENTS.md.local")}\`. The skill's script ` +
		`resolves that location, takes the run lock, and lists the transcripts to mine (Cursor and omp, all worktrees); ` +
		`never compute the index or write \`AGENTS.md.local\` into a worktree by hand. Update the memory only for ` +
		`high-signal recurring user corrections and durable workspace facts. Exclude one-off/transient details and ` +
		`secrets. If no meaningful updates exist, respond exactly: No high-signal memory updates.`
	);
}

function parsePositiveInt(value: string | undefined, fallback: number): number {
	if (!value) return fallback;
	const parsed = Number.parseInt(value, 10);
	return Number.isFinite(parsed) && parsed > 0 ? parsed : fallback;
}

function readEnvValue(primary: string, legacy: string): string | undefined {
	return process.env[primary] ?? process.env[legacy];
}

function loadState(root: string): ContinualLearningState {
	const fallback: ContinualLearningState = {
		version: 1,
		lastRunAtMs: 0,
		turnsSinceLastRun: 0,
		lastTranscriptMtimeMs: null,
		lastProcessedGenerationId: null,
		trialStartedAtMs: null,
	};
	const path = resolve(stateDir(root), "continual-learning.json");
	if (!existsSync(path)) return fallback;
	try {
		const parsed = JSON.parse(readFileSync(path, "utf-8")) as Partial<ContinualLearningState>;
		if (parsed.version !== 1) return fallback;
		return {
			version: 1,
			lastRunAtMs:
				typeof parsed.lastRunAtMs === "number" && Number.isFinite(parsed.lastRunAtMs) ? parsed.lastRunAtMs : 0,
			turnsSinceLastRun:
				typeof parsed.turnsSinceLastRun === "number" &&
				Number.isFinite(parsed.turnsSinceLastRun) &&
				parsed.turnsSinceLastRun >= 0
					? parsed.turnsSinceLastRun
					: 0,
			lastTranscriptMtimeMs:
				typeof parsed.lastTranscriptMtimeMs === "number" && Number.isFinite(parsed.lastTranscriptMtimeMs)
					? parsed.lastTranscriptMtimeMs
					: null,
			lastProcessedGenerationId:
				typeof parsed.lastProcessedGenerationId === "string" ? parsed.lastProcessedGenerationId : null,
			trialStartedAtMs:
				typeof parsed.trialStartedAtMs === "number" && Number.isFinite(parsed.trialStartedAtMs)
					? parsed.trialStartedAtMs
					: null,
		};
	} catch {
		return fallback;
	}
}

/** Written to a sibling file and renamed, so a reader never sees half a state. */
function saveState(root: string, state: ContinualLearningState): void {
	const path = resolve(stateDir(root), "continual-learning.json");
	const temporary = `${path}.${process.pid}.tmp`;
	writeFileSync(temporary, `${JSON.stringify(state, null, 2)}\n`, "utf-8");
	renameSync(temporary, path);
}

/**
 * Runs `update` while holding the cadence claim lock of `root`, so two sessions
 * stopping together cannot both read the same counters and both trigger a run.
 * Returns undefined, without running `update`, when the lock stays taken.
 */
function withCadenceLock<T>(root: string, update: () => T): T | undefined {
	const lock = resolve(stateDir(root), "continual-learning.json.lock");
	mkdirSync(dirname(lock), { recursive: true });
	const deadline = Date.now() + CLAIM_LOCK_WAIT_MS;
	for (;;) {
		try {
			closeSync(openSync(lock, "wx"));
			break;
		} catch (error) {
			if (!(error instanceof Error) || !("code" in error) || error.code !== "EEXIST") throw error;
			try {
				if (Date.now() - statSync(lock).mtimeMs > CLAIM_LOCK_STALE_MS) {
					// Rename is atomic: of several sessions clearing a dead lock, one succeeds.
					const aside = `${lock}.stale.${process.pid}`;
					renameSync(lock, aside);
					unlinkSync(aside);
					continue;
				}
			} catch {
				continue; // released or cleared by another session meanwhile
			}
			if (Date.now() >= deadline) return undefined;
			Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 15);
		}
	}
	try {
		return update();
	} finally {
		try {
			unlinkSync(lock);
		} catch {
			// already cleared as stale
		}
	}
}

/** True while a learning run in any worktree holds the skill's run lock. */
function learningRunInProgress(root: string): boolean {
	const lock = resolve(stateDir(root), "continual-learning-omp.lock");
	try {
		let startedAtMs = statSync(lock).mtimeMs;
		try {
			const holder: unknown = JSON.parse(readFileSync(lock, "utf-8"));
			if (
				holder &&
				typeof holder === "object" &&
				"startedAt" in holder &&
				typeof holder.startedAt === "number" &&
				Number.isFinite(holder.startedAt)
			) {
				startedAtMs = holder.startedAt * 1000;
			}
		} catch {
			// mid-write: the file's own age is close enough
		}
		return Date.now() - startedAtMs < RUN_LOCK_TTL_MS;
	} catch {
		return false;
	}
}

function transcriptMtimeMs(ctx: StopContext): number | null {
	const file = ctx.sessionManager?.getSessionFile?.();
	if (!file) return null;
	try {
		return statSync(file).mtimeMs;
	} catch {
		return null;
	}
}

export default function continualLearning(pi: ContinualLearningPi): void {
	pi.setLabel?.("Continual Learning");

	// True when the previous session_stop triggered a learning continuation, so
	// the learning run's own stop is not counted as a user turn (mirrors the
	// Cursor hook's loop_count === 0 guard).
	let lastStopTriggeredRun = false;

	pi.on("session_stop", (_event: unknown, ctx: StopContext) => {
		try {
			const cwd = ctx.cwd ?? process.cwd();
			if (isThrowaway(cwd)) return;
			const root = memoryRoot(cwd);
			if (isThrowaway(root)) return;
			const countedTurn = !lastStopTriggeredRun;
			lastStopTriggeredRun = false;

			// A stop that cannot get the claim lock is not counted; the next one is.
			const triggered = withCadenceLock(root, () => {
				const state = loadState(root);
				const now = Date.now();
				const turnsSinceLastRun = state.turnsSinceLastRun + (countedTurn ? 1 : 0);

				const trialRaw = readEnvValue("CONTINUAL_LEARNING_TRIAL_MODE", "CONTINUOUS_LEARNING_TRIAL_MODE");
				const trialEnabled = !!trialRaw && ["1", "true", "yes", "on"].includes(trialRaw.trim().toLowerCase());
				if (trialEnabled && countedTurn && state.trialStartedAtMs === null) {
					state.trialStartedAtMs = now;
				}

				const trialDurationMinutes = parsePositiveInt(
					readEnvValue(
						"CONTINUAL_LEARNING_TRIAL_DURATION_MINUTES",
						"CONTINUOUS_LEARNING_TRIAL_DURATION_MINUTES",
					),
					TRIAL_DEFAULT_DURATION_MINUTES,
				);
				const inTrialWindow =
					trialEnabled &&
					state.trialStartedAtMs !== null &&
					now - state.trialStartedAtMs < trialDurationMinutes * 60_000;

				const effectiveMinTurns = inTrialWindow
					? parsePositiveInt(
							readEnvValue("CONTINUAL_LEARNING_TRIAL_MIN_TURNS", "CONTINUOUS_LEARNING_TRIAL_MIN_TURNS"),
							TRIAL_DEFAULT_MIN_TURNS,
						)
					: parsePositiveInt(
							readEnvValue("CONTINUAL_LEARNING_MIN_TURNS", "CONTINUOUS_LEARNING_MIN_TURNS"),
							DEFAULT_MIN_TURNS,
						);
				const effectiveMinMinutes = inTrialWindow
					? parsePositiveInt(
							readEnvValue("CONTINUAL_LEARNING_TRIAL_MIN_MINUTES", "CONTINUOUS_LEARNING_TRIAL_MIN_MINUTES"),
							TRIAL_DEFAULT_MIN_MINUTES,
						)
					: parsePositiveInt(
							readEnvValue("CONTINUAL_LEARNING_MIN_MINUTES", "CONTINUOUS_LEARNING_MIN_MINUTES"),
							DEFAULT_MIN_MINUTES,
						);
				const minutesSinceLastRun =
					state.lastRunAtMs > 0 ? Math.floor((now - state.lastRunAtMs) / 60_000) : Number.POSITIVE_INFINITY;

				const mtimeMs = transcriptMtimeMs(ctx);
				const hasTranscriptAdvanced =
					mtimeMs !== null && (state.lastTranscriptMtimeMs === null || mtimeMs > state.lastTranscriptMtimeMs);

				const shouldTrigger =
					countedTurn &&
					turnsSinceLastRun >= effectiveMinTurns &&
					minutesSinceLastRun >= effectiveMinMinutes &&
					hasTranscriptAdvanced &&
					// Another worktree's run is mining these transcripts already; keep counting.
					!learningRunInProgress(root);

				if (shouldTrigger) {
					state.lastRunAtMs = now;
					state.turnsSinceLastRun = 0;
					state.lastTranscriptMtimeMs = mtimeMs;
					saveState(root, state);
					return true;
				}

				state.turnsSinceLastRun = turnsSinceLastRun;
				saveState(root, state);
				return false;
			});

			if (triggered) {
				lastStopTriggeredRun = true;
				return { continue: true, additionalContext: followupMessage(cwd, root) };
			}
		} catch (error) {
			ctx.ui?.notify?.(`continual-learning hook failed: ${String(error)}`, "warning");
		}
		return undefined;
	});

	// Manual trigger: /continual-learning forces a learning pass immediately.
	pi.registerCommand?.("continual-learning", {
		description: "Mine recent transcripts and update the repository's AGENTS.md.local now",
		handler: async (_args: unknown, ctx: StopContext) => {
			const cwd = ctx.cwd ?? process.cwd();
			const root = memoryRoot(cwd);
			withCadenceLock(root, () => {
				const state = loadState(root);
				state.lastRunAtMs = Date.now();
				state.turnsSinceLastRun = 0;
				state.lastTranscriptMtimeMs = transcriptMtimeMs(ctx);
				saveState(root, state);
			});
			await pi.sendUserMessage(followupMessage(cwd, root), { deliverAs: "followUp" });
		},
	});
}
