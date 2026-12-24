import { describe, expect, it } from "vitest";
import { filterBySubject, sameIds, subjectsOf, UNSORTED } from "./subjects";

const docs = [
  { id: "1", status: "ready", subject: "Biology" },
  { id: "2", status: "processing", subject: "Biology" },
  { id: "3", status: "ready", subject: "chemistry" },
  { id: "4", status: "ready", subject: null },
  { id: "5", status: "failed", subject: "Algebra" },
];

describe("subjects", () => {
  it("groups by subject A to Z, ignoring case, and only ready documents can be picked", () => {
    expect(subjectsOf(docs)).toEqual([
      { name: "Algebra", ids: [], total: 1 },
      { name: "Biology", ids: ["1"], total: 2 },
      { name: "chemistry", ids: ["3"], total: 1 },
    ]);
    expect(subjectsOf([])).toEqual([]);
  });

  it("filters to all, one subject, or the unsorted", () => {
    expect(filterBySubject(docs, null)).toHaveLength(5);
    expect(filterBySubject(docs, "Biology").map((d) => d.id)).toEqual(["1", "2"]);
    expect(filterBySubject(docs, UNSORTED).map((d) => d.id)).toEqual(["4"]);
    expect(filterBySubject(docs, "Physics")).toEqual([]);
  });

  it("compares selections without caring about order", () => {
    expect(sameIds(["a", "b"], ["b", "a"])).toBe(true);
    expect(sameIds(["a"], ["a", "b"])).toBe(false);
    expect(sameIds([], [])).toBe(true);
  });
});
