import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { App } from "../src/app";

it("renders the shell", async () => {
  render(<App />);
  expect((await screen.findByRole("banner")).textContent).toContain("a2kay");
});
