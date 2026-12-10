import { defineSteps } from "@amiceli/vitest-cucumber";
import { fireEvent, screen } from "@testing-library/react";
import { expect } from "vitest";

const switchTo = (theme: "dark" | "light") => async () => {
  fireEvent.click(await screen.findByRole("button", { name: `Switch to ${theme} theme` }));
};
const pageIs = (theme: "dark" | "light") => () =>
  expect(document.documentElement.classList.contains("dark")).toBe(theme === "dark");

// `Step` matches a phrase under any keyword (`When` and `And` are different types to the library, so a typed step misses its `And` use).
defineSteps(({ Step }) => {
  Step("the owner switches to the dark theme", switchTo("dark"));
  Step("the owner switches to the light theme", switchTo("light"));
  Step("the page is dark", pageIs("dark"));
  Step("the page is light", pageIs("light"));
});
