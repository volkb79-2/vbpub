import type { TmuxSession } from "./mdtTmux";

export interface DetachedRestorePlan {
  detached: TmuxSession[];
  attachedCount: number;
  alreadyOpeningCount: number;
}

export function planDetachedRestore(
  sessions: readonly TmuxSession[],
  openingSessionIds: ReadonlySet<string>,
): DetachedRestorePlan {
  const attachedCount = sessions.filter((session) => session.attached).length;
  const alreadyOpeningCount = sessions.filter(
    (session) => !session.attached && openingSessionIds.has(session.id),
  ).length;
  const detached = sessions.filter(
    (session) =>
      !session.attached &&
      session.cls !== "IDLE" &&
      !openingSessionIds.has(session.id),
  );
  return { detached, attachedCount, alreadyOpeningCount };
}

export function gatherArgs(targetId: string, includeAttached: boolean): string[] {
  return includeAttached
    ? ["gather", targetId, "--include-attached"]
    : ["gather", targetId];
}

export function cleanArgs(includeReview: boolean): string[] {
  return includeReview ? ["clean", "--all"] : ["clean"];
}
