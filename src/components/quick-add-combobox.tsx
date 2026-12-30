"use client";

import { useEffect, useId, useMemo, useState, type FocusEvent, type KeyboardEvent } from "react";
import {
  getAutocompleteMatches,
  indexAutocompleteCandidates,
  normalizeAutocompleteWords
} from "@/features/shopping/autocomplete";
import type { AutocompleteCandidate } from "@/features/shopping/suggestions";

type StoreOption = { id: string; name: string };
const nameKey = (name: string) => name.trim().replace(/\s+/g, " ").toLowerCase();
const candidateKey = (item: AutocompleteCandidate) => nameKey(item.displayName);

export function QuickAddCombobox({
  action,
  candidates,
  stores
}: {
  action: (formData: FormData) => void | Promise<void>;
  candidates: AutocompleteCandidate[];
  stores: StoreOption[];
}) {
  const listboxId = useId();
  const [itemValue, setItemValue] = useState("");
  const [storeId, setStoreId] = useState("");
  const [storeChosenManually, setStoreChosenManually] = useState(false);
  const [open, setOpen] = useState(false);
  const [activeName, setActiveName] = useState<string | null>(null);
  const [history, setHistory] = useState<{ query: string; items: AutocompleteCandidate[] }>();
  const query = normalizeAutocompleteWords(itemValue).join(" ");

  useEffect(() => {
    if (!open || Array.from(query.replaceAll(" ", "")).length < 2) return;
    const controller = new AbortController();
    const timer = setTimeout(async () => {
      try {
        const response = await fetch(`/api/grocery-suggestions?${new URLSearchParams({ q: query })}`, {
          signal: controller.signal
        });
        if (!response.ok) return;
        const items: AutocompleteCandidate[] = await response.json();
        if (controller.signal.aborted) return;
        setHistory({ query, items });
      } catch {
        // Keep instant suggestions usable when the history lookup is unavailable.
      }
    }, 200);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [open, query]);

  const historyItems = history?.query === query ? history.items : undefined;
  const indexedCandidates = useMemo(() => {
    if (!historyItems?.length) return indexAutocompleteCandidates(candidates);
    const byName = new Map(candidates.map((item) => [candidateKey(item), item]));
    for (const item of historyItems) {
      const key = candidateKey(item);
      if (item.groceryItemId) {
        for (const term of item.matchTerms) {
          const aliasKey = nameKey(term);
          if (aliasKey !== key && byName.get(aliasKey)?.groceryItemId === null) byName.delete(aliasKey);
        }
      }
      const local = byName.get(key);
      byName.set(key, { ...item, matchTerms: [...new Set([...item.matchTerms, ...(local?.matchTerms ?? [])])] });
    }
    return indexAutocompleteCandidates([...byName.values()]);
  }, [candidates, historyItems]);
  const matches = useMemo(() => getAutocompleteMatches(indexedCandidates, itemValue), [indexedCandidates, itemValue]);
  const activeIndex = matches.findIndex((item) => candidateKey(item) === activeName);
  const visible = open && matches.length > 0 && normalizeAutocompleteWords(itemValue).length > 0;

  async function handleSubmit(formData: FormData) {
    await action(formData);
    setItemValue("");
    setStoreId("");
    setStoreChosenManually(false);
    setHistory(undefined);
    setOpen(false);
    setActiveName(null);
  }

  function selectCandidate(candidate: AutocompleteCandidate) {
    setItemValue(candidate.displayName);
    if (!storeChosenManually) {
      setStoreId(stores.some((store) => store.id === candidate.storeId) ? candidate.storeId! : "");
    }
    setOpen(false);
    setActiveName(null);
  }

  function handleKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === "Escape") {
      setOpen(false);
      setActiveName(null);
      return;
    }
    if ((event.key === "ArrowDown" || event.key === "ArrowUp") && matches.length > 0) {
      event.preventDefault();
      setOpen(true);
      const nextIndex = event.key === "ArrowDown"
        ? (activeIndex + 1) % matches.length
        : activeIndex <= 0 ? matches.length - 1 : activeIndex - 1;
      setActiveName(candidateKey(matches[nextIndex]));
      return;
    }
    if (event.key === "Enter" && visible && activeIndex >= 0) {
      event.preventDefault();
      selectCandidate(matches[activeIndex]);
    }
  }

  function handleBlur(event: FocusEvent<HTMLDivElement>) {
    if (!event.currentTarget.contains(event.relatedTarget as Node | null)) {
      setOpen(false);
      setActiveName(null);
    }
  }

  return (
    <form action={handleSubmit} className="quick-add">
      <div className="field autocomplete-field" onBlur={handleBlur}>
        <label htmlFor={`${listboxId}-input`}>Item</label>
        <div className="autocomplete-control">
          <input
            id={`${listboxId}-input`}
            name="rawText"
            required
            value={itemValue}
            autoComplete="off"
            role="combobox"
            aria-autocomplete="list"
            aria-expanded={visible}
            aria-controls={listboxId}
            aria-activedescendant={visible && activeIndex >= 0 ? `${listboxId}-option-${activeIndex}` : undefined}
            onChange={(event) => {
              const value = event.currentTarget.value;
              setItemValue(value);
              setOpen(normalizeAutocompleteWords(value).length > 0);
              setActiveName(null);
            }}
            onFocus={() => setOpen(normalizeAutocompleteWords(itemValue).length > 0)}
            onKeyDown={handleKeyDown}
          />
          {visible ? (
            <div id={listboxId} className="autocomplete-listbox" role="listbox" aria-label="Grocery suggestions">
              {matches.map((candidate, index) => (
                <button
                  key={`${candidate.groceryItemId ?? candidate.displayName}-${candidate.storeId ?? "any"}`}
                  id={`${listboxId}-option-${index}`}
                  type="button"
                  role="option"
                  aria-selected={activeIndex === index}
                  className="autocomplete-option"
                  tabIndex={-1}
                  onPointerDown={(event) => event.preventDefault()}
                  onMouseEnter={() => setActiveName(candidateKey(candidate))}
                  onClick={() => selectCandidate(candidate)}
                >
                  <span>{candidate.displayName}</span>{" "}
                  <small>{stores.find((store) => store.id === candidate.storeId)?.name ?? "Any Store"}</small>
                </button>
              ))}
            </div>
          ) : null}
        </div>
      </div>
      <label className="field">
        Store
        <select name="storeId" value={storeId} onChange={(event) => {
          setStoreId(event.currentTarget.value);
          setStoreChosenManually(true);
        }}>
          <option value="">Any Store</option>
          {stores.map((store) => (
            <option key={store.id} value={store.id}>
              {store.name}
            </option>
          ))}
        </select>
      </label>
      <button className="primary-button">Add item</button>
    </form>
  );
}
