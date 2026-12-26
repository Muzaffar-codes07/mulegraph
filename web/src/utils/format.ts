/** Format an integer paise amount as Indian rupees (e.g. 11200000 -> "₹1,12,000"). */
export const rupees = (paise: number): string =>
  new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: 0,
  }).format(paise / 100);
