import { requireCapability } from "@/features/auth/authorization";
import { isExpectedAuthError } from "@/features/auth/errors";
import { lookupAutocompleteHistory } from "@/features/shopping/history-lookup";

export const dynamic = "force-dynamic";

export async function GET(request: Request) {
  const headers = { "Cache-Control": "private, no-store" };
  try {
    const { householdId } = await requireCapability("request");
    const query = new URL(request.url).searchParams.get("q") ?? "";
    return Response.json(await lookupAutocompleteHistory(householdId, query), { headers });
  } catch (error) {
    if (!isExpectedAuthError(error)) throw error;
    return Response.json([], { status: 403, headers });
  }
}
