-- Apply the same word normalization to indexed names, aliases, and purchase labels.
CREATE FUNCTION public.grocery_search_words(value text) RETURNS text
LANGUAGE sql IMMUTABLE STRICT PARALLEL SAFE
AS $$
  SELECT btrim(regexp_replace(lower(normalize(value, NFKC)), '[^[:alnum:]]+', ' ', 'g'))
$$;

CREATE INDEX "GroceryItem_autocomplete_words_idx" ON "GroceryItem"
  USING gin (to_tsvector('simple', public.grocery_search_words("canonicalName")));
CREATE INDEX "GroceryAlias_autocomplete_words_idx" ON "GroceryAlias"
  USING gin (to_tsvector('simple', public.grocery_search_words(alias)));
CREATE INDEX "ListItem_autocomplete_purchase_words_idx" ON "ListItem"
  USING gin (to_tsvector('simple', public.grocery_search_words("displayName")))
  WHERE status IN ('purchased', 'substituted');
