import { execFile } from "node:child_process";

export interface TmuxPane {
  pane_id: string;
  path: string;
  command: string;
}

export interface TmuxSession {
  id: string;
  name: string;
  created: number;
  path: string;
  windows: number;
  attached: boolean;
  attached_ttys: string[];
  label: string;
  kind: string;
  panes: TmuxPane[];
  cls: string;
  reason: string;
}

export class MdtTmuxError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "MdtTmuxError";
  }
}

export async function listSessions(command: string): Promise<TmuxSession[]> {
  const stdout = await run(command, ["list", "--json"]);
  let value: unknown;
  try {
    value = JSON.parse(stdout);
  } catch {
    throw new MdtTmuxError(
      `The remote command '${command} list --json' returned invalid JSON. ` +
        "Update the MDT cockpit image or check the configured mdt-tmux command.",
    );
  }

  if (!Array.isArray(value)) {
    throw new MdtTmuxError(
      `The remote command '${command} list --json' returned JSON that is not a session list.`,
    );
  }

  return value.map((item, index) => parseSession(item, index));
}

function run(command: string, args: string[]): Promise<string> {
  return new Promise((resolve, reject) => {
    execFile(command, args, { encoding: "utf8" }, (error, stdout, stderr) => {
      if (error) {
        if ((error as NodeJS.ErrnoException).code === "ENOENT") {
          reject(
            new MdtTmuxError(
              `Cannot find '${command}' in the remote extension host. ` +
                "Confirm this container has mdt-tmux installed, or set MDT Cockpit: tmux Command.",
            ),
          );
          return;
        }

        const detail = stderr.trim() || error.message;
        reject(
          new MdtTmuxError(
            `The remote command '${command} list --json' failed: ${detail}`,
          ),
        );
        return;
      }

      resolve(stdout);
    });
  });
}

function parseSession(value: unknown, index: number): TmuxSession {
  if (!isRecord(value)) {
    throw badSession(index, "expected an object");
  }

  const { id, name, created, path, windows, attached, attached_ttys, label, kind, panes, cls, reason } = value;
  if (typeof id !== "string" || !/^\$\d+$/.test(id)) {
    throw badSession(index, "session id is missing or is not a tmux session id");
  }
  if (typeof name !== "string" || typeof cls !== "string" || typeof reason !== "string") {
    throw badSession(index, "name, class, or reason is missing");
  }
  if (typeof created !== "number" || typeof path !== "string" || typeof windows !== "number") {
    throw badSession(index, "created time, path, or window count is invalid");
  }
  if (typeof attached !== "boolean" || !Array.isArray(attached_ttys) || !Array.isArray(panes)) {
    throw badSession(index, "client or pane state is invalid");
  }
  if (typeof label !== "string" || typeof kind !== "string") {
    throw badSession(index, "agent label or kind is invalid");
  }

  const parsedPanes = panes.map((pane, paneIndex) => {
    if (!isRecord(pane) || typeof pane.pane_id !== "string" ||
        typeof pane.path !== "string" || typeof pane.command !== "string") {
      throw badSession(index, `pane ${paneIndex + 1} is invalid`);
    }
    return { pane_id: pane.pane_id, path: pane.path, command: pane.command };
  });

  if (attached_ttys.some((tty) => typeof tty !== "string")) {
    throw badSession(index, "attached client list is invalid");
  }

  return {
    id,
    name,
    created,
    path,
    windows,
    attached,
    attached_ttys,
    label,
    kind,
    panes: parsedPanes,
    cls,
    reason,
  };
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function badSession(index: number, detail: string): MdtTmuxError {
  return new MdtTmuxError(`Session entry ${index + 1} from mdt-tmux is invalid: ${detail}.`);
}
