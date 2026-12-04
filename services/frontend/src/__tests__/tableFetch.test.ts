import { beforeEach, expect, it, vi } from "vitest";
import { SyncError } from "../sync/outbox";

const http = vi.hoisted(() => ({ fetchFilingTable: vi.fn() }));
vi.mock("../sync/config", async (orig) => ({ ...(await orig<typeof import("../sync/config")>()), FILING_SYNC_MODE: "server" }));
vi.mock("../sync/http", async (orig) => ({ ...(await orig<typeof import("../sync/http")>()), ...http }));

import { api } from "../api";

beforeEach(() => { http.fetchFilingTable.mockReset(); api.resetTableStatus(); });

it("404 표는 두 번 불러도 한 번만 요청하고 같은 오류로 끝낸다(#417)", async () => {
  const gone = new SyncError(404, null, null, "not found");
  http.fetchFilingTable.mockRejectedValue(gone);
  await expect(api.table("old-1")).rejects.toBe(gone);
  await expect(api.table("old-1")).rejects.toBe(gone);
  expect(http.fetchFilingTable).toHaveBeenCalledTimes(1);
  expect(api.tableStatus("old-1")).toBe("missing");
  api.resetTableStatus();
  await expect(api.table("old-1")).rejects.toBe(gone);
  expect(http.fetchFilingTable).toHaveBeenCalledTimes(2);
});

it("일시 오류(503)는 다시 부르면 다시 요청한다", async () => {
  http.fetchFilingTable.mockRejectedValue(new SyncError(503, null, null, "unavailable"));
  await expect(api.table("t-503")).rejects.toThrow();
  await expect(api.table("t-503")).rejects.toThrow();
  expect(http.fetchFilingTable).toHaveBeenCalledTimes(2);
  expect(api.tableStatus("t-503")).toBe("error");
});
