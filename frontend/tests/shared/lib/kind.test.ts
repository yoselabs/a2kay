import { expect, it } from "vitest";
import { kindBucket, stampLetters, titledFields } from "@/shared/lib/kind";

it("a kind always lands on the same bucket", () => {
  expect(kindBucket("kind-a")).toBe(kindBucket("kind-a"));
});

it("every kind lands in 0..7, whatever its spelling", () => {
  for (const kind of ["", "kind-a", "kind-b", "x".repeat(500), "ünï-ködé", "0042"]) {
    const b = kindBucket(kind);
    expect(Number.isInteger(b)).toBe(true);
    expect(b).toBeGreaterThanOrEqual(0);
    expect(b).toBeLessThan(8);
  }
});

it("many kinds spread over the buckets rather than piling into one", () => {
  const seen = new Set(Array.from({ length: 100 }, (_, n) => kindBucket(`kind-${n}`)));
  expect(seen.size).toBe(8);
});

it("a stamp is two letters: the first letters of a hyphenated name, else its first two", () => {
  expect(stampLetters("kind-a")).toBe("Ka");
  expect(stampLetters("kind-b")).toBe("Kb");
  expect(stampLetters("alpha")).toBe("Al");
  expect(stampLetters("x")).toBe("X");
  expect(stampLetters("")).toBe("?");
});

it("a ref the server titled becomes {ref, title}, single or in a list; a ref with no title and any other value stay as sent", () => {
  const row = {
    fields: { who: "person/ada", all: ["person/ada", "person/bo"], tone: "soon", n: 3 },
    titles: { "person/ada": "Ada Lovelace" },
  };
  expect(titledFields(row)).toEqual({
    who: { ref: "person/ada", title: "Ada Lovelace" },
    all: [{ ref: "person/ada", title: "Ada Lovelace" }, "person/bo"],
    tone: "soon",
    n: 3,
  });
  expect(titledFields({ fields: { who: "person/ada" } })).toEqual({ who: "person/ada" });
  expect(titledFields({})).toEqual({});
});
