import { startPolling as sharedStartPolling, type Poller } from "../../shared/poller.js"

export type { Poller } from "../../shared/poller.js"

export function startPolling(intervalMs: number, tick: () => Promise<void>): Poller {
  return sharedStartPolling(intervalMs, tick, "skill-override")
}
