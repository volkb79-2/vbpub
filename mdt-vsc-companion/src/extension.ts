import * as vscode from "vscode";
import { listSessions, MdtTmuxError, TmuxSession } from "./mdtTmux";
import { cleanArgs, gatherArgs, planDetachedRestore } from "./sessionActions";

const openingSessionIds = new Set<string>();
let restoreInProgress = false;

export function activate(context: vscode.ExtensionContext): void {
  context.subscriptions.push(
    vscode.commands.registerCommand("mdtCockpit.restoreDetachedSessions", async () => {
      await restoreDetachedSessions();
    }),
    vscode.commands.registerCommand("mdtCockpit.openTmuxSession", async () => {
      await pickAndOpenSession();
    }),
    vscode.commands.registerCommand("mdtCockpit.gatherTmuxSessions", async () => {
      await pickGatherDestination();
    }),
    vscode.commands.registerCommand("mdtCockpit.cleanTmuxSessions", async () => {
      await cleanTmuxSessions();
    }),
    vscode.commands.registerCommand("mdtCockpit.configureRestoreBehavior", async () => {
      await vscode.commands.executeCommand(
        "workbench.action.openSettings",
        "@id:mdtCockpit.cleanBeforeRestore",
      );
    }),
    vscode.window.onDidCloseTerminal((terminal) => {
      const sessionId = terminalSessionIds.get(terminal);
      if (sessionId) {
        openingSessionIds.delete(sessionId);
        terminalSessionIds.delete(terminal);
      }
    }),
  );
}

const terminalSessionIds = new Map<vscode.Terminal, string>();

export function deactivate(): void {}

async function restoreDetachedSessions(): Promise<void> {
  if (restoreInProgress) {
    void vscode.window.showInformationMessage("MDT Cockpit: a restore action is already running.");
    return;
  }
  restoreInProgress = true;
  try {
    const config = vscode.workspace.getConfiguration("mdtCockpit");
    if (config.get<boolean>("cleanBeforeRestore") === true) {
      const command = tmuxCommand();
      if (!command) {
        void vscode.window.showErrorMessage(
          "MDT Cockpit: tmux Command is empty and has no contributed default. Set it in Settings.",
        );
        return;
      }
      const shellIntegrationEnabled = vscode.workspace
        .getConfiguration("terminal.integrated.shellIntegration")
        .get<boolean>("enabled");
      if (shellIntegrationEnabled === false) {
        void vscode.window.showErrorMessage(
          "MDT Cockpit: Clean Before Restore needs terminal shell integration. Enable `terminal.integrated.shellIntegration.enabled`, or turn off Clean Before Restore in MDT Cockpit settings.",
        );
        return;
      }
      let cleaned: boolean;
      try {
        cleaned = await runInteractiveClean(command);
      } catch (error) {
        void vscode.window.showErrorMessage(
          `MDT Cockpit: could not start the cleanup terminal: ${errorMessage(error)}`,
        );
        return;
      }
      if (!cleaned) {
        return;
      }
    }

    const sessions = await readSessions();
    if (!sessions) {
      return;
    }
    if (sessions.length === 0) {
      void vscode.window.showInformationMessage("MDT Cockpit: no tmux sessions are running.");
      return;
    }

    const plan = planDetachedRestore(sessions, openingSessionIds);
    const { attachedCount, alreadyOpeningCount, detached } = plan;
    if (detached.length === 0) {
      const message = attachedCount > 0
        ? `MDT Cockpit: all ${attachedCount} session(s) already have a tmux client. Use Open tmux Session to attach another.`
        : alreadyOpeningCount > 0
          ? `MDT Cockpit: ${alreadyOpeningCount} detached session(s) are already opening.`
          : "MDT Cockpit: there are no detached tmux sessions to restore.";
      void vscode.window.showInformationMessage(message);
      return;
    }

    let opened = 0;
    const failures: string[] = [];
    for (const session of detached) {
      try {
        createSessionTerminal(session, true);
        opened += 1;
      } catch (error) {
        failures.push(`${session.name}: ${errorMessage(error)}`);
      }
    }

    const summary = [`Opened ${opened} detached tmux session(s) in VS Code terminals.`];
    if (attachedCount > 0) {
      summary.push(`Skipped ${attachedCount} session(s) that already have a client.`);
    }
    if (failures.length > 0) {
      summary.push(`${failures.length} terminal(s) could not be created.`);
      await vscode.window.showWarningMessage(summary.join(" "), "Show details").then((choice) => {
        if (choice === "Show details") {
          void vscode.window.showErrorMessage(failures.join("\n"));
        }
      });
      return;
    }
    void vscode.window.showInformationMessage(summary.join(" "));
  } finally {
    restoreInProgress = false;
  }
}

async function runInteractiveClean(command: string): Promise<boolean> {
  const terminal = vscode.window.createTerminal({
    name: "MDT tmux cleanup",
    shellPath: "bash",
    shellArgs: ["-i"],
    env: { TMUX: "" },
    message: "Review cleanup prompts. `--all` adds REVIEW candidates; `a` approves the current and remaining candidates, while `q` or Ctrl+D keeps the remainder.\r\n",
    iconPath: new vscode.ThemeIcon("trash"),
  });
  try {
    terminal.show(true);
  } catch (error) {
    terminal.dispose();
    throw error;
  }

  const outcome = await vscode.window.withProgress(
    {
      location: vscode.ProgressLocation.Notification,
      title: "Running interactive mdt-tmux clean --all",
      cancellable: false,
    },
    async (): Promise<CleanOutcome> => {
      const shell = await waitForShellIntegration(terminal);
      if (shell.kind !== "ready") {
        return { kind: "closed" };
      }

      return await runCleanExecution(terminal, shell.integration, command);
    },
  );

  if (outcome.kind === "completed" && outcome.exitCode === 0) {
    terminal.dispose();
    return true;
  }
  if (outcome.kind === "completed") {
    void vscode.window.showErrorMessage(
      `MDT Cockpit: mdt-tmux clean --all exited with status ${String(outcome.exitCode)}. Restore was not started; review the cleanup terminal.`,
    );
  } else if (outcome.kind === "failed") {
    void vscode.window.showErrorMessage(
      `MDT Cockpit: could not run mdt-tmux clean --all: ${outcome.message}. Restore was not started.`,
    );
  } else if (outcome.kind === "closed") {
    void vscode.window.showInformationMessage(
      "MDT Cockpit: the cleanup terminal closed before shell integration or cleanup completed. Restore was not started. Enable terminal shell integration or turn off Clean Before Restore in Settings.",
    );
  }
  return false;
}

type CleanOutcome =
  | { kind: "completed"; exitCode: number | undefined }
  | { kind: "closed" }
  | { kind: "failed"; message: string };

type ShellWaitOutcome = { kind: "ready"; integration: vscode.TerminalShellIntegration } | { kind: "closed" };

function waitForShellIntegration(terminal: vscode.Terminal): Promise<ShellWaitOutcome> {
  if (terminal.shellIntegration) {
    return Promise.resolve({ kind: "ready", integration: terminal.shellIntegration });
  }

  return new Promise((resolve) => {
    let settled = false;
    const subscriptions: vscode.Disposable[] = [];
    const finish = (outcome: ShellWaitOutcome): void => {
      if (settled) {
        return;
      }
      settled = true;
      subscriptions.forEach((subscription) => subscription.dispose());
      resolve(outcome);
    };

    subscriptions.push(
      vscode.window.onDidChangeTerminalShellIntegration((event) => {
        if (event.terminal === terminal) {
          finish({ kind: "ready", integration: event.shellIntegration });
        }
      }),
      vscode.window.onDidCloseTerminal((closed) => {
        if (closed === terminal) {
          finish({ kind: "closed" });
        }
      }),
    );

    if (terminal.shellIntegration) {
      finish({ kind: "ready", integration: terminal.shellIntegration });
    }
  });
}

function runCleanExecution(
  terminal: vscode.Terminal,
  integration: vscode.TerminalShellIntegration,
  command: string,
): Promise<CleanOutcome> {
  return new Promise((resolve) => {
    let settled = false;
    let execution: vscode.TerminalShellExecution | undefined;
    const subscriptions: vscode.Disposable[] = [];
    const finish = (outcome: CleanOutcome): void => {
      if (settled) {
        return;
      }
      settled = true;
      subscriptions.forEach((subscription) => subscription.dispose());
      resolve(outcome);
    };

    subscriptions.push(
      vscode.window.onDidCloseTerminal((closed) => {
        if (closed === terminal) {
          finish({ kind: "closed" });
        }
      }),
      vscode.window.onDidEndTerminalShellExecution((event) => {
        if (event.terminal === terminal && event.execution === execution) {
          finish({ kind: "completed", exitCode: event.exitCode });
        }
      }),
    );

    try {
      const commandLine = [command, ...cleanArgs(true)].map(quoteShellArgument).join(" ");
      execution = integration.executeCommand(commandLine);
    } catch (error) {
      finish({ kind: "failed", message: errorMessage(error) });
    }
  });
}

function quoteShellArgument(value: string): string {
  return `'${value.replace(/'/g, "'\\''")}'`;
}

async function pickAndOpenSession(): Promise<void> {
  const sessions = await readSessions();
  if (!sessions) {
    return;
  }
  if (sessions.length === 0) {
    void vscode.window.showInformationMessage("MDT Cockpit: no tmux sessions are running.");
    return;
  }

  const items = sessions.map((session) => ({
    label: `${session.cls}  ${session.label || session.name}`,
    description: `${session.id} · ${session.windows} window(s) · ${session.panes.length} pane(s) · ${session.attached ? "attached" : "detached"}`,
    detail: [session.reason, session.path].filter(Boolean).join(" · "),
    session,
  }));
  const selected = await vscode.window.showQuickPick(items, {
    placeHolder: "Choose a tmux session to open in a new VS Code terminal",
    matchOnDescription: true,
    matchOnDetail: true,
  });
  if (!selected) {
    return;
  }

  if (selected.session.attached) {
    const clients = selected.session.attached_ttys.length;
    const clientText = clients === 1 ? "1 client" : `${clients} clients`;
    const choice = await vscode.window.showWarningMessage(
      `Session '${selected.session.name}' already has ${clientText}. A second terminal will share its panes and input. Continue?`,
      { modal: true },
      "Attach another client",
    );
    if (choice !== "Attach another client") {
      return;
    }
  }

  try {
    createSessionTerminal(selected.session, false);
  } catch (error) {
    void vscode.window.showErrorMessage(`MDT Cockpit: ${errorMessage(error)}`);
  }
}

async function pickGatherDestination(): Promise<void> {
  const sessions = await readSessions();
  if (!sessions) {
    return;
  }
  if (sessions.length < 2) {
    void vscode.window.showInformationMessage(
      "MDT Cockpit: gather needs at least two tmux sessions (one destination and one source).",
    );
    return;
  }

  const items = sessions.map((session) => ({
    label: `${session.cls}  ${session.label || session.name}`,
    description: `${session.id} · ${session.windows} window(s) · ${session.panes.length} pane(s) · ${session.attached ? "attached" : "detached"}`,
    detail: [session.reason, session.path].filter(Boolean).join(" · "),
    session,
  }));
  const destination = await vscode.window.showQuickPick(items, {
    placeHolder: "Choose the tmux session that will keep the gathered windows",
    matchOnDescription: true,
    matchOnDetail: true,
  });
  if (!destination) {
    return;
  }

  if (destination.session.attached) {
    const choice = await vscode.window.showWarningMessage(
      `Destination '${destination.session.name}' already has a tmux client. The gather terminal will attach another client to it after moving windows. Continue?`,
      { modal: true },
      "Use this destination",
    );
    if (choice !== "Use this destination") {
      return;
    }
  }

  const hasAttachedSource = sessions.some(
    (session) => session.id !== destination.session.id && session.attached,
  );
  let includeAttached = false;
  if (hasAttachedSource) {
    const sourceChoice = await vscode.window.showQuickPick(
      [
        {
          label: "Detached source sessions only",
          description: "Recommended; attached sessions stay where they are.",
          includeAttached: false,
        },
        {
          label: "Include attached source sessions…",
          description: "Moving the last window can detach other clients.",
          includeAttached: true,
        },
      ],
      { placeHolder: "Which source sessions may mdt-tmux gather?" },
    );
    if (!sourceChoice) {
      return;
    }
    includeAttached = sourceChoice.includeAttached;
  }

  if (includeAttached) {
    const choice = await vscode.window.showWarningMessage(
      "Gathering attached source sessions can move windows that other clients are using, and can detach those clients when a source loses its last window. The CLI will still ask before each source session.",
      { modal: true },
      "Include attached sources",
    );
    if (choice !== "Include attached sources") {
      return;
    }
  }

  const command = tmuxCommand();
  if (!command) {
    void vscode.window.showErrorMessage(
      "MDT Cockpit: tmux Command is empty and has no contributed default. Set it in Settings.",
    );
    return;
  }
  if (openingSessionIds.has(destination.session.id)) {
    void vscode.window.showInformationMessage(
      `MDT Cockpit: session '${destination.session.name}' is already opening in a VS Code terminal.`,
    );
    return;
  }

  let terminal: vscode.Terminal | undefined;
  try {
    terminal = vscode.window.createTerminal({
      name: `MDT gather → [${destination.session.id}] ${destination.session.label || destination.session.name}`,
      shellPath: command,
      shellArgs: gatherArgs(destination.session.id, includeAttached),
      env: { TMUX: "" },
      message:
        "mdt-tmux will show a plan and ask before each source. A source may be left alone at its prompt; Ctrl+D stops the remaining prompts.\r\n",
      iconPath: new vscode.ThemeIcon("layers"),
    });
    openingSessionIds.add(destination.session.id);
    terminalSessionIds.set(terminal, destination.session.id);
    terminal.show(false);
  } catch (error) {
    openingSessionIds.delete(destination.session.id);
    if (terminal) {
      terminalSessionIds.delete(terminal);
      terminal.dispose();
    }
    void vscode.window.showErrorMessage(`MDT Cockpit: ${errorMessage(error)}`);
  }
}

async function cleanTmuxSessions(): Promise<void> {
  const command = tmuxCommand();
  if (!command) {
    void vscode.window.showErrorMessage(
      "MDT Cockpit: tmux Command is empty and has no contributed default. Set it in Settings.",
    );
    return;
  }

  const choice = await vscode.window.showQuickPick(
    [
      {
        label: "Suggested cleanup candidates",
        description: "Run `mdt-tmux clean`; the CLI prompts per candidate, and `a` approves the rest.",
        includeReview: false,
      },
      {
        label: "Include REVIEW candidates…",
        description: "Run `mdt-tmux clean --all`; REVIEW panes may hold stopped or background work.",
        includeReview: true,
      },
    ],
    { placeHolder: "Choose which cleanup candidates mdt-tmux may offer" },
  );
  if (!choice) {
    return;
  }

  if (choice.includeReview) {
    const confirmation = await vscode.window.showWarningMessage(
      "REVIEW sessions can still hold background jobs or stopped agents. Inspect each pane; at a prompt, `a` approves the current and remaining candidates.",
      { modal: true },
      "Review candidates",
    );
    if (confirmation !== "Review candidates") {
      return;
    }
  }

  let terminal: vscode.Terminal | undefined;
  try {
    terminal = vscode.window.createTerminal({
      name: "MDT tmux cleanup",
      shellPath: command,
      shellArgs: cleanArgs(choice.includeReview),
      env: { TMUX: "" },
      message:
        "Review cleanup prompts. The CLI skips attached, current, and kept sessions; `a` approves the current and remaining candidates, while `q` or Ctrl+D keeps the remainder.\r\n",
      iconPath: new vscode.ThemeIcon("trash"),
    });
    terminal.show(false);
  } catch (error) {
    terminal?.dispose();
    void vscode.window.showErrorMessage(
      `MDT Cockpit: could not start the cleanup terminal: ${errorMessage(error)}`,
    );
  }
}

async function readSessions(): Promise<TmuxSession[] | undefined> {
  const command = tmuxCommand();
  if (!command) {
    void vscode.window.showErrorMessage(
      "MDT Cockpit: tmux Command is empty and has no contributed default. Set it in Settings.",
    );
    return undefined;
  }

  try {
    return await listSessions(command);
  } catch (error) {
    const message = errorMessage(error);
    void vscode.window.showErrorMessage(`MDT Cockpit: ${message}`);
    return undefined;
  }
}

function createSessionTerminal(session: TmuxSession, preserveFocus: boolean): void {
  if (openingSessionIds.has(session.id)) {
    throw new MdtTmuxError(`Session '${session.name}' is already opening in a VS Code terminal.`);
  }

  const command = tmuxCommand();
  if (!command) {
    throw new MdtTmuxError("tmux Command is empty and has no contributed default. Set it in Settings.");
  }

  const displayName = session.label || session.name;
  const terminal = vscode.window.createTerminal({
    name: `MDT tmux [${session.id}] ${displayName}`,
    shellPath: command,
    shellArgs: ["go", session.id],
    env: { TMUX: "" },
    message: `Attaching to ${session.name}. Use Ctrl+Space, then d to detach.\r\n`,
    iconPath: new vscode.ThemeIcon("terminal"),
  });

  openingSessionIds.add(session.id);
  terminalSessionIds.set(terminal, session.id);
  try {
    terminal.show(preserveFocus);
  } catch (error) {
    openingSessionIds.delete(session.id);
    terminalSessionIds.delete(terminal);
    terminal.dispose();
    throw error;
  }
}

function tmuxCommand(): string | undefined {
  const config = vscode.workspace.getConfiguration("mdtCockpit");
  const configured = config.get<string>("tmuxCommand")?.trim();
  return configured || config.inspect<string>("tmuxCommand")?.defaultValue?.trim();
}

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}
