import { expect, test } from "vitest";

import { rupees } from "./format";

test("formats paise using Indian rupee grouping", () => {
  expect(rupees(11200000)).toBe("₹1,12,000");
  expect(rupees(450000)).toBe("₹4,500");
  expect(rupees(100000000)).toBe("₹10,00,000");
  expect(rupees(0)).toBe("₹0");
});
