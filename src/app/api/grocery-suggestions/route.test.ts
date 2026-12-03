import { beforeEach, describe, expect, it, vi } from "vitest";
import { requireCapability } from "@/features/auth/authorization";
import { AuthenticationRequiredError } from "@/features/auth/errors";
import { lookupAutocompleteHistory } from "@/features/shopping/history-lookup";
import { GET } from "./route";

vi.mock("@/features/auth/authorization", () => ({ requireCapability: vi.fn() }));
vi.mock("@/features/shopping/history-lookup", () => ({ lookupAutocompleteHistory: vi.fn() }));

beforeEach(() => vi.resetAllMocks());

describe("grocery suggestions endpoint", () => {
  it("uses the authenticated household and prevents shared caching", async () => {
    vi.mocked(requireCapability).mockResolvedValue({ householdId: "my-household" } as Awaited<ReturnType<typeof requireCapability>>);
    vi.mocked(lookupAutocompleteHistory).mockResolvedValue([]);
    const response = await GET(new Request("http://localhost/api/grocery-suggestions?q=cot&householdId=other"));
    expect(requireCapability).toHaveBeenCalledWith("request");
    expect(lookupAutocompleteHistory).toHaveBeenCalledWith("my-household", "cot");
    expect(response.headers.get("Cache-Control")).toBe("private, no-store");
    expect(await response.json()).toEqual([]);
  });

  it("rejects an unauthenticated request before looking up items", async () => {
    vi.mocked(requireCapability).mockRejectedValue(new AuthenticationRequiredError());
    const response = await GET(new Request("http://localhost/api/grocery-suggestions?q=cot"));
    expect(response.status).toBe(403);
    expect(lookupAutocompleteHistory).not.toHaveBeenCalled();
  });

  it("surfaces unexpected errors to the framework", async () => {
    vi.mocked(requireCapability).mockRejectedValue(new Error("unavailable"));
    await expect(GET(new Request("http://localhost/api/grocery-suggestions"))).rejects.toThrow("unavailable");
  });
});
