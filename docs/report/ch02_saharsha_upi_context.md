# Chapter 2 (Saharsha's Section): UPI Fraud Landscape, NPCI Statistics & RBI Context

## 2.1 Growth of UPI and Emerging Mule Fraud

- **Scale of UPI in India:** Unified Payments Interface (UPI) processed over 131 billion transactions in FY 2023–24 and continues to grow past 15+ billion transactions per month (NPCI UPI Product Statistics, 2024–2025).
- **Transaction mix & ticket size:** Published NPCI statistics show roughly a ~35–40% P2P vs ~60–65% P2M volume split, with P2M transactions dominating low-value retail payments and P2P carrying higher average ticket sizes (overall mean ticket size ~₹1,400–₹1,600).
- **Diurnal activity:** Retail and P2P payments peak during daytime business hours (10:00–13:00 IST) and evening hours (18:00–21:00 IST), with minimal volume between 00:00 and 05:00 IST.

## 2.2 Scam Typologies & Money-Mule Networks

1. **Digital-arrest scams:** High-value extortion targeting elderly and salaried victims (₹50,000–₹10,00,000 in 1–3 transfers).
2. **Fake investment scams:** Multi-instalment transfers from salaried victims over several days (₹10,000–₹5,00,000).
3. **Fake job / task scams:** High-frequency small "fee" transfers from students and job seekers (₹2,000–₹50,000).
4. **Laundering via mule layers:** Stolen funds move `Victim -> L1 Mule -> L2 Mule -> Cash-out (ATM / high-value merchant)` across multiple banks within minutes to hours to evade single-bank velocity rules.
5. **Mule recruitment:** Lured students (1–3% commission), rented/sold accounts, and reactivated dormant accounts.

## 2.3 Existing Controls & RBI MuleHunter.AI

- **Single-bank rule engines:** Traditional per-account thresholds miss cross-bank chains and generate high false-positive rates on legitimate high-turnover accounts (shopkeepers, festival collections, group bill splits).
- **RBI MuleHunter.AI:** Announced by the Reserve Bank of India Innovation Hub (RBIH) to detect mule accounts using AI/ML across banks. Because MuleHunter.AI is a closed institutional system and real UPI data is restricted under privacy/banking regulations, no public benchmark exists for academic experimentation.
- **Why MuleGraph is needed:** Provides a reproducible, synthetic, NPCI-calibrated UPI-style world with exact rupee-level ground truth (`taint_ledger`) to evaluate graph-based detection, forward money tracing, and cross-bank blind-spot impact.

## Citations to Include

- NPCI UPI Product Statistics (volume, value, P2P/P2M split): https://www.npci.org.in/what-we-do/upi/product-statistics
- RBI Annual Report (Payment & Settlement Systems / Fraud trends) and RBIH MuleHunter.AI press releases (2024–2025).
