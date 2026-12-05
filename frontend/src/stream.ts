import { check, entry, Entry, HttpError } from "./api";

export function sequence(id: string, incident: string): bigint {
  const [owner, number, ...rest] = id.split(".");
  if (owner !== incident || rest.length || !/^(0|[1-9]\d{0,18})$/.test(number ?? ""))
    throw Error("Invalid event ID.");
  const seq = BigInt(number);
  if (seq > 9223372036854775807n) throw Error("Invalid event ID.");
  return seq;
}
export function advance(previous: string, event: Entry, incident: string): boolean {
  const last = sequence(previous, incident),
    next = sequence(event.id, incident);
  if (next <= last) return false;
  if (next !== last + 1n) throw Error("Timeline gap. Replaying from last confirmed event.");
  return true;
}
export async function readFrames(
  response: Response,
  accept: (e: Entry) => void,
  signal: AbortSignal,
) {
  if (!response.headers.get("content-type")?.startsWith("text/event-stream") || !response.body)
    throw Error("Invalid stream.");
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
        if (frame.startsWith(":")) continue;
        const lines = frame.split("\n"),
          id = lines.find((v) => v.startsWith("id: "))?.slice(4);
        const data = lines.find((v) => v.startsWith("data: "))?.slice(6);
        const item = entry.parse(JSON.parse(data ?? "null"));
        if (id !== item.id) throw Error("Invalid stream identity.");
        if (!signal.aborted) accept(item);
      }
      if (buffer.length > 32768) throw Error("Invalid stream size.");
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
) {
  let cursor = initial,
    delay = 500;
  while (!signal.aborted) {
    try {
      const response = await check(
        await fetch("/api/v1/incidents/" + incident + "/events", {
          signal,
          headers: { "Last-Event-ID": cursor },
          cache: "no-store",
          credentials: "same-origin",
        }),
      );
      if (signal.aborted) return;
      status("Live");
      await readFrames(
        response,
        (item) => {
          if (advance(cursor, item, incident)) {
            onEvent(item);
            cursor = item.id;
            delay = 500;
          }
        },
        signal,
      );
    } catch (e) {
      if (signal.aborted || (e instanceof HttpError && e.status === 401)) return;
      if (e instanceof HttpError && [409, 410, 422].includes(e.status)) {
        status("Replay unavailable · reload incident");
        return;
      }
    }
    if (signal.aborted) return;
    status("Disconnected · reconnecting");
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
