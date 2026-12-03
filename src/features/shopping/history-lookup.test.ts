import { describe, expect, it } from "vitest";
import { prisma } from "@/lib/prisma";
import { addCatalogItem, cleanupTestHousehold, createTestHousehold } from "@/test/factories/db";
import { lookupAutocompleteHistory } from "./history-lookup";
import { addRequest } from "./shopping.service";
import { getAutocompleteCandidates } from "./suggestions";

describe("Quick Add history lookup", () => {
  it("finds an uncataloged purchase older than the ten most recent trips", async () => {
    const fixture = await createTestHousehold("old purchase");
    const householdId = fixture.household.id;
    try {
      for (let index = 0; index < 11; index++) {
        const completedAt = new Date(Date.UTC(2026, 6, index + 1));
        await prisma.shoppingTrip.create({ data: {
          household: { connect: { id: householdId } },
          activeShopper: { connect: { id: fixture.admin.id } },
          store: { connect: { id: fixture.stores[0].id } },
          status: "completed",
          completedAt,
          shoppingList: { create: {
            householdId, status: "completed", completedAt,
            items: { create: {
              displayName: index ? `New item ${index}` : "Cottage cheese",
              rawText: index ? `New item ${index}` : "Cottage cheese",
              category: "Dairy", status: "purchased", requestedById: fixture.admin.id
            } }
          } }
        } });
      }
      expect(await getAutocompleteCandidates(householdId)).not.toEqual(expect.arrayContaining([
        expect.objectContaining({ displayName: "Cottage cheese" })
      ]));
      const expected = expect.objectContaining({ displayName: "Cottage cheese", storeId: null, groceryItemId: null, score: 1 });
      expect(await lookupAutocompleteHistory(householdId, "COT che")).toEqual([expected]);
      await prisma.groceryItem.createMany({
        data: Array.from({ length: 7 }, (_, index) => ({
          householdId, canonicalName: `Cottage cheese variety ${index}`, category: "Dairy"
        }))
      });
      const exactMatches = await lookupAutocompleteHistory(householdId, "Cottage cheese");
      expect(exactMatches).toHaveLength(6);
      expect(exactMatches[0]).toEqual(expected);
      expect(await lookupAutocompleteHistory(householdId, "che cot")).toEqual([]);
      expect(await lookupAutocompleteHistory(householdId, "c")).toEqual([]);
      expect(await lookupAutocompleteHistory("other-household", "cot")).toEqual([]);
      const current = await addRequest({ householdId, requestedById: fixture.admin.id, rawText: "COTTAGE CHEESE" });
      expect(await lookupAutocompleteHistory(householdId, "cot")).not.toEqual(expect.arrayContaining([expected]));
      await prisma.listItem.delete({ where: { id: current.id } });
      const catalog = await addCatalogItem({
        householdId, canonicalName: "Fresh curds", aliases: ["cottage cheese"], category: "Dairy", storeId: fixture.stores[1].id
      });
      const aliasMatches = await lookupAutocompleteHistory(householdId, "cottage cheese");
      expect(aliasMatches).toEqual(expect.arrayContaining([expect.objectContaining({
        displayName: "Fresh curds", groceryItemId: catalog.id, storeId: fixture.stores[1].id, score: 1
      })]));
      expect(aliasMatches.some((item) => item.displayName === "Cottage cheese")).toBe(false);
    } finally {
      await cleanupTestHousehold(fixture);
    }
  });

  it("matches aliases and applies only the currently enabled saved store", async () => {
    const fixture = await createTestHousehold("old preference");
    const householdId = fixture.household.id;
    try {
      const storeId = fixture.stores[0].id;
      const item = await addCatalogItem({ householdId, canonicalName: "Cottage cheese", category: "Dairy", storeId, aliases: ["curd cheese"] });
      expect(await lookupAutocompleteHistory(householdId, "CUR CHE")).toEqual([
        expect.objectContaining({ displayName: "Cottage cheese", groceryItemId: item.id, storeId, matchTerms: ["Cottage cheese", "curd cheese"] })
      ]);
      await prisma.store.update({ where: { id: storeId }, data: { enabled: false } });
      expect(await lookupAutocompleteHistory(householdId, "cot")).toEqual([
        expect.objectContaining({ displayName: "Cottage cheese", storeId: null })
      ]);
      await addRequest({ householdId, requestedById: fixture.admin.id, rawText: "curd cheese", storeId: null });
      expect(await lookupAutocompleteHistory(householdId, "cur")).toEqual([]);
    } finally {
      await cleanupTestHousehold(fixture);
    }
  });
});
