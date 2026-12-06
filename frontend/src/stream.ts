import { check, entry, Entry, HttpError } from "./api";

class InvalidTimeline extends Error {}
const frameLimit = 32 * 1024;
const encoder = new TextEncoder();

function checkSize(text: string) {
  if (text.length > frameLimit || encoder.encode(text).length > frameLimit)
    throw new InvalidTimeline("Invalid stream size.");
}

export function sequence(id: string, incident: string): bigint {
  const [owner, number, ...rest] = id.split(".");
  if (owner !== incident || rest.length || !/^(0|[1-9]\d{0,18})$/.test(number ?? ""))
    throw new InvalidTimeline("Invalid event ID.");
  const seq = BigInt(number);
  if (seq > 9223372036854775807n) throw new InvalidTimeline("Invalid event ID.");
  return seq;
}
export function advance(previous: string, event: Entry, incident: string): boolean {
  const last = sequence(previous, incident),
    next = sequence(event.id, incident);
  if (next <= last) return false;
  if (next !== last + 1n) throw new InvalidTimeline("Timeline gap.");
  return true;
}
export async function readFrames(
  response: Response,
  accept: (e: Entry) => void,
  signal: AbortSignal,
) {
  if (!response.headers.get("content-type")?.startsWith("text/event-stream") || !response.body)
    throw new InvalidTimeline("Invalid stream.");
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  try {
    while (!signal.aborted) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += value;
      let end;
      while ((end = buffer.indexOf("\n\n")) >= 0) {
        const frame = buffer.slice(0, end);
        buffer = buffer.slice(end + 2);
        checkSize(frame);
        if (frame.startsWith(":") && !frame.includes("\n")) continue;
        const lines = frame.split("\n");
        if (lines.length !== 2 || !lines[0].startsWith("id: ") || !lines[1].startsWith("data: "))
          throw new InvalidTimeline("Malformed timeline frame.");
        let item: Entry;
        try {
          item = entry.parse(JSON.parse(lines[1].slice(6)));
        } catch {
          throw new InvalidTimeline("Unsupported timeline event.");
        }
        if (lines[0].slice(4) !== item.id) throw new InvalidTimeline("Invalid stream identity.");
        if (!signal.aborted) accept(item);
      }
      checkSize(buffer.endsWith("\n") ? buffer.slice(0, -1) : buffer);
    }
  } finally {
    await reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}
export async function follow(
  incident: string,
  initial: string,
  signal: AbortSignal,
  onEvent: (e: Entry) => void,
  status: (s: string) => void,
  reload: () => Promise<string>,
  refreshHistories?: () => Promise<void>,
) {
  let cursor = initial,
    delay = 500,
    needsReset = false,
    resets = 0,
    reconnecting = false;
  while (!signal.aborted) {
    try {
      if (needsReset) {
        if (resets >= 3) {
          status("Timeline reset failed · reopen incident");
          return;
        }
        resets++;
        status("Refreshing timeline and recovery data");
        cursor = await reload();
        if (signal.aborted) return;
        sequence(cursor, incident);
        needsReset = false;
      } else if (reconnecting && refreshHistories) {
        // If the refresh fails, the next attempt must rebuild authoritative state.
        needsReset = true;
        await refreshHistories();
        signal.throwIfAborted();
        needsReset = false;
      }
      const response = await fetch("/api/v1/incidents/" + incident + "/events", {
        signal,
        headers: { "Last-Event-ID": cursor },
        cache: "no-store",
        credentials: "same-origin",
      });
      if (signal.aborted) return;
      await check(response);
      status("Live");
      await readFrames(
        response,
        (item) => {
          if (advance(cursor, item, incident)) {
            onEvent(item);
            cursor = item.id;
            delay = 500;
            resets = 0;
          }
        },
        signal,
      );
    } catch (e) {
      if (signal.aborted || (e instanceof HttpError && e.status === 401)) return;
      if (
        e instanceof InvalidTimeline ||
        (e instanceof HttpError && [409, 410, 422].includes(e.status))
      )
        needsReset = true;
    }
    if (signal.aborted) return;
    reconnecting = true;
    status(needsReset ? "Timeline stale · resetting" : "Disconnected · reconnecting");
    await new Promise<void>((resolve) => {
      const finish = () => {
        clearTimeout(timer);
        signal.removeEventListener("abort", finish);
        resolve();
      };
      const timer = setTimeout(finish, delay);
      signal.addEventListener("abort", finish, { once: true });
    });
    delay = Math.min(8000, delay * 2);
  }
}
