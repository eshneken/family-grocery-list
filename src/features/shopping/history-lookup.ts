import { Prisma } from "@prisma/client";
import { prisma } from "@/lib/prisma";
import { AUTOCOMPLETE_RESULT_LIMIT, normalizeAutocompleteWords } from "./autocomplete";
import type { AutocompleteCandidate } from "./suggestions";

export const AUTOCOMPLETE_QUERY_LIMIT = 120;

/** Searches indexed words across the household catalog and all completed purchases. */
export async function lookupAutocompleteHistory(householdId: string, query: string) {
  const words = normalizeAutocompleteWords(query.slice(0, AUTOCOMPLETE_QUERY_LIMIT));
  if (Array.from(words.join("")).length < 2) return [];
  // Word normalization admits only letters and numbers. Both patterns are SQL parameters.
  const prefixQuery = words.map((word) => `'${word}':*`).join(" & ");
  const orderedWords = `(^| )${words.join("[^ ]* ([^ ]+ )*")}`;
  const normalizedQuery = words.join(" ");
  const fullPrefix = normalizedQuery + "%";
  const rows = await prisma.$queryRaw<Array<Omit<AutocompleteCandidate, "matchTerms"> & { term: string }>>(Prisma.sql`
    WITH matching_terms AS (
      SELECT g.id AS catalog_id, g."canonicalName" AS name, g.category,
             g."canonicalName" AS term, true AS canonical, NULL::timestamp AS bought
      FROM "GroceryItem" g
      WHERE g."householdId" = ${householdId}
        AND to_tsvector('simple', public.grocery_search_words(g."canonicalName")) @@ to_tsquery('simple', ${prefixQuery})
      UNION ALL
      SELECT g.id, g."canonicalName", g.category, a.alias, false, NULL::timestamp
      FROM "GroceryAlias" a JOIN "GroceryItem" g ON g.id = a."groceryItemId"
      WHERE g."householdId" = ${householdId}
        AND to_tsvector('simple', public.grocery_search_words(a.alias)) @@ to_tsquery('simple', ${prefixQuery})
      UNION ALL
      SELECT g.id, coalesce(g."canonicalName", i."displayName"), coalesce(g.category, i.category),
             i."displayName", g.id IS NULL OR lower(g."canonicalName") = lower(i."displayName"), t."completedAt"
      FROM "ListItem" i
      JOIN "ShoppingTrip" t ON t."shoppingListId" = i."shoppingListId"
      LEFT JOIN LATERAL (
        SELECT g.id, g."canonicalName", g.category
        FROM "GroceryItem" g
        WHERE g."householdId" = t."householdId"
          AND (g.id = i."groceryItemId" OR (i."groceryItemId" IS NULL AND (
            lower(g."canonicalName") = lower(i."displayName")
            OR EXISTS (SELECT 1 FROM "GroceryAlias" a WHERE a."groceryItemId" = g.id
              AND lower(a.alias) = lower(i."displayName"))
          )))
        ORDER BY (lower(g."canonicalName") = lower(i."displayName")) DESC, g.id
        LIMIT 1
      ) g ON true
      WHERE t."householdId" = ${householdId} AND t.status = 'completed'
        AND i.status IN ('purchased', 'substituted')
        AND to_tsvector('simple', public.grocery_search_words(i."displayName")) @@ to_tsquery('simple', ${prefixQuery})
    ), matching_items AS (
      SELECT *, public.grocery_search_words(term) AS words,
             lower(btrim(regexp_replace(name, '[[:space:]]+', ' ', 'g'))) AS name_key
      FROM matching_terms
    ), eligible AS (
      SELECT *, CASE WHEN words = ${normalizedQuery} THEN (CASE WHEN canonical THEN 0 ELSE 1 END)
                     ELSE (CASE WHEN canonical THEN 2 ELSE 4 END)
                          + (CASE WHEN words LIKE ${fullPrefix} THEN 0 ELSE 1 END) END AS quality
      FROM matching_items
      WHERE words ~ ${orderedWords}
        AND NOT EXISTS (
          SELECT 1 FROM "ShoppingList" l JOIN "ListItem" i ON i."shoppingListId" = l.id
          WHERE l."householdId" = ${householdId} AND l.status = 'collecting'
            AND (i."groceryItemId" = catalog_id
              OR lower(btrim(regexp_replace(i."displayName", '[[:space:]]+', ' ', 'g'))) = name_key)
        )
    ), ranked AS (
      SELECT *, count(bought) OVER (PARTITION BY name_key)::int AS score,
             max(bought) OVER (PARTITION BY name_key) AS last_bought,
             row_number() OVER (PARTITION BY name_key ORDER BY catalog_id IS NULL, quality, bought DESC NULLS LAST, term, catalog_id) AS choice
      FROM eligible
    )
    SELECT r.name AS "displayName", r.category, r.catalog_id AS "groceryItemId",
           s.id AS "storeId", r.score, r.term
    FROM ranked r
    LEFT JOIN "GroceryItem" g ON g.id = r.catalog_id
    LEFT JOIN "Store" s ON s.id = g."defaultStoreId" AND s."householdId" = g."householdId"
      AND s.enabled AND NOT g."anyStore"
    WHERE choice = 1
    ORDER BY r.quality, r.score DESC, r.last_bought DESC NULLS LAST, r.name_key
    LIMIT ${AUTOCOMPLETE_RESULT_LIMIT}
  `);
  return rows.map(({ term, ...item }) => ({
    ...item,
    matchTerms: [...new Set([item.displayName, term])]
  }));
}
