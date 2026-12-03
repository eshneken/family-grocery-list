// @vitest-environment jsdom

import "@testing-library/jest-dom/vitest";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { createElement } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { QuickAddCombobox } from "./quick-add-combobox";
import type { AutocompleteCandidate } from "@/features/shopping/suggestions";

const stores = [
  { id: "giant", name: "Giant" },
  { id: "whole-foods", name: "Whole Foods" }
];

const candidates: AutocompleteCandidate[] = [
  {
    displayName: "Makoto Ginger Salad Dressing",
    matchTerms: ["Makoto Ginger Salad Dressing", "ginger dressing"],
    score: 10,
    groceryItemId: "dressing",
    category: "Pantry",
    storeId: "giant"
  },
  {
    displayName: "Milk",
    matchTerms: ["Milk"],
    score: 8,
    groceryItemId: "milk",
    category: "Dairy",
    storeId: null
  }
];

function setup(overrides = candidates) {
  const action = vi.fn();
  render(createElement(QuickAddCombobox, { action, candidates: overrides, stores }));
  return { action, input: screen.getByRole("combobox", { name: "Item" }), store: screen.getByLabelText("Store") };
}

afterEach(() => vi.unstubAllGlobals());

describe("QuickAddCombobox", () => {
  it("shows an older exact name above six instant suggestions with longer names", async () => {
    const oldPurchase = { displayName: "Cottage cheese", matchTerms: ["Cottage cheese"], score: 1, groceryItemId: null, category: "Dairy", storeId: null };
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json([oldPurchase])));
    const { input } = setup(Array.from({ length: 6 }, (_, index) => {
      const displayName = `Cottage cheese variety ${index}`;
      return { ...oldPurchase, displayName, matchTerms: [displayName], score: 10 };
    }));
    fireEvent.change(input, { target: { value: "Cottage cheese" } });
    const exactMatch = await screen.findByRole("option", { name: "Cottage cheese Any Store" });
    const options = within(screen.getByRole("listbox")).getAllByRole("option");
    expect(options).toHaveLength(6);
    expect(options[0]).toBe(exactMatch);
  });

  it("merges history matches with the instant list and keeps the latest saved store", async () => {
    const remote = { ...candidates[0], storeId: "whole-foods" };
    const lookup = vi.fn().mockResolvedValue(Response.json([remote]));
    vi.stubGlobal("fetch", lookup);
    const { input, store } = setup();
    fireEvent.change(input, { target: { value: "g" } });
    expect(screen.getByRole("option", { name: /Makoto/ })).toBeVisible();
    expect(lookup).not.toHaveBeenCalled();
    fireEvent.change(input, { target: { value: "ging" } });
    expect(screen.getByRole("option", { name: /Makoto.*Giant/ })).toBeVisible();
    fireEvent.keyDown(input, { key: "ArrowDown" });
    expect(await screen.findByRole("option", { name: /Makoto.*Whole Foods/ })).toHaveAttribute("aria-selected", "true");
    fireEvent.keyDown(input, { key: "Enter" });
    expect(store).toHaveValue("whole-foods");
    expect(lookup).toHaveBeenCalledTimes(1);
  });

  it("replaces an uncataloged spelling with its resolved saved-store suggestion", async () => {
    const legacy = { ...candidates[0], displayName: "Ginger dressing", matchTerms: ["Ginger dressing"], groceryItemId: null, storeId: null };
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json([candidates[0]])));
    const { input, store } = setup([legacy]);
    fireEvent.change(input, { target: { value: "ging" } });
    expect(screen.getByRole("option", { name: "Ginger dressing Any Store" })).toBeVisible();
    await screen.findByRole("option", { name: /Makoto/ });
    expect(within(screen.getByRole("listbox")).getAllByRole("option")).toHaveLength(1);
    fireEvent.click(screen.getByRole("option", { name: /Makoto/ }));
    expect(store).toHaveValue("giant");
  });

  it("ignores a late response after the shopper changes the query", async () => {
    let finish!: (response: Response) => void;
    const lookup = vi.fn()
      .mockReturnValueOnce(new Promise<Response>((resolve) => { finish = resolve; }))
      .mockResolvedValueOnce(new Response(null, { status: 503 }));
    vi.stubGlobal("fetch", lookup);
    const { input } = setup();
    fireEvent.change(input, { target: { value: "ging" } });
    await waitFor(() => expect(lookup).toHaveBeenCalledTimes(1));
    const { signal } = lookup.mock.calls[0][1];
    fireEvent.change(input, { target: { value: "mil" } });
    expect(signal.aborted).toBe(true);
    await act(async () => finish(Response.json(candidates)));
    await waitFor(() => expect(lookup).toHaveBeenCalledTimes(2));
    expect(screen.getByRole("option", { name: /Milk/ })).toBeVisible();
    expect(screen.queryByRole("option", { name: /Makoto/ })).not.toBeInTheDocument();
  });

  it.each(["whole-foods", ""])("preserves a manual store selection of %s even for a store-specific suggestion", (selected) => {
    const { input, store } = setup();
    fireEvent.change(store, { target: { value: selected } });
    fireEvent.change(input, { target: { value: "ging" } });
    fireEvent.click(screen.getByRole("option", { name: /Makoto/ }));
    expect(store).toHaveValue(selected);
  });

  it("resets an automatically selected store when switching to a generic suggestion", () => {
    const { input, store } = setup();
    fireEvent.change(input, { target: { value: "ging" } });
    fireEvent.click(screen.getByRole("option", { name: /Makoto/ }));
    expect(store).toHaveValue("giant");
    fireEvent.change(input, { target: { value: "milk" } });
    fireEvent.click(screen.getByRole("option", { name: /Milk/ }));
    expect(store).toHaveValue("");
  });

  it("falls back to Any Store when the saved store is unavailable", () => {
    const { input, store } = setup([{ ...candidates[0], storeId: "disabled" }]);
    fireEvent.change(input, { target: { value: "ging" } });
    fireEvent.click(screen.getByRole("option", { name: /Makoto/ }));
    expect(store).toHaveValue("");
  });

  it("opens after one character and selecting a result fills canonical case and its store without submitting", () => {
    const { action, input, store } = setup();
    fireEvent.change(input, { target: { value: "DRESS" } });

    expect(input).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByRole("listbox", { name: "Grocery suggestions" })).toBeVisible();
    const option = screen.getByRole("option", { name: /Makoto Ginger Salad Dressing/ });
    fireEvent.pointerDown(option);
    fireEvent.click(option);

    expect(input).toHaveValue("Makoto Ginger Salad Dressing");
    expect(store).toHaveValue("giant");
    expect(input).toHaveAttribute("aria-expanded", "false");
    expect(action).not.toHaveBeenCalled();
  });

  it("supports Arrow keys, active-descendant state, Enter selection, and Escape", () => {
    const { input } = setup();
    fireEvent.change(input, { target: { value: "m" } });
    fireEvent.keyDown(input, { key: "ArrowDown" });
    expect(input).toHaveAttribute("aria-activedescendant");
    expect(screen.getByRole("option", { name: /Makoto/ })).toHaveAttribute("aria-selected", "true");

    fireEvent.keyDown(input, { key: "ArrowUp" });
    expect(screen.getByRole("option", { name: /Milk/ })).toHaveAttribute("aria-selected", "true");
    fireEvent.keyDown(input, { key: "Enter" });
    expect(input).toHaveValue("Milk");

    fireEvent.change(input, { target: { value: "m" } });
    fireEvent.keyDown(input, { key: "Escape" });
    expect(input).toHaveAttribute("aria-expanded", "false");
  });

  it("keeps manual store choices and ignores a candidate whose store is unavailable", () => {
    const unavailable = [{ ...candidates[0], storeId: "disabled-store" }];
    const { input, store } = setup(unavailable);
    fireEvent.change(store, { target: { value: "whole-foods" } });
    fireEvent.change(input, { target: { value: "ging" } });
    fireEvent.click(screen.getByRole("option", { name: /Makoto Ginger Salad Dressing/ }));

    expect(store).toHaveValue("whole-foods");
    expect(input).toHaveValue("Makoto Ginger Salad Dressing");
  });

  it("allows unmatched free-form text and closes when focus leaves or input is cleared", () => {
    const { input } = setup();
    fireEvent.change(input, { target: { value: "mystery item" } });
    expect(input).toHaveValue("mystery item");
    expect(screen.queryByRole("listbox")).not.toBeInTheDocument();

    fireEvent.change(input, { target: { value: "milk" } });
    expect(screen.getByRole("listbox")).toBeVisible();
    fireEvent.blur(input, { relatedTarget: document.body });
    expect(screen.queryByRole("listbox")).not.toBeInTheDocument();

    fireEvent.focus(input);
    expect(screen.getByRole("listbox")).toBeVisible();
    fireEvent.change(input, { target: { value: "" } });
    expect(screen.queryByRole("listbox")).not.toBeInTheDocument();
  });

  it("wraps keyboard navigation and leaves Enter alone until an option is active", () => {
    const { input } = setup();
    fireEvent.change(input, { target: { value: "m" } });
    fireEvent.keyDown(input, { key: "Enter" });
    expect(input).toHaveValue("m");

    fireEvent.keyDown(input, { key: "ArrowUp" });
    expect(screen.getByRole("option", { name: /Milk/ })).toHaveAttribute("aria-selected", "true");
    fireEvent.keyDown(input, { key: "ArrowDown" });
    expect(screen.getByRole("option", { name: /Makoto/ })).toHaveAttribute("aria-selected", "true");
  });

  it("clears the item and store after a successful submission", async () => {
    const { action, input, store } = setup();
    fireEvent.change(input, { target: { value: "Milk" } });
    fireEvent.change(store, { target: { value: "giant" } });
    fireEvent.click(screen.getByRole("button", { name: "Add item" }));

    await waitFor(() => expect(action).toHaveBeenCalledOnce());
    await waitFor(() => expect(input).toHaveValue(""));
    expect(store).toHaveValue("");

    // A manual override belongs to one request, not every later request in this page.
    fireEvent.change(input, { target: { value: "ging" } });
    fireEvent.click(screen.getByRole("option", { name: /Makoto/ }));
    expect(store).toHaveValue("giant");
  });
});
