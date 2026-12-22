# ADR-0001: Days are numbered from 1

- **Status:** Accepted
- **Date:** 2026-12-22

## Context

The simulated period is 45 days starting 2026-06-01. Different parts of the project counted these days differently:
- The 04 TRD splits and the report use days 1–24 for training, 25–30 for validation and 31–45 for testing.
- The web day picker used 31–45 for the test window.
- The API (PR #1) used 0–44.

A mismatch would quietly shift every split and every "day N" on screen by one.

## Decision

Day 1 is 2026-06-01, and day N covers the 24 hours after day N−1 ends. The API, web app, evaluation code, experiments and report all use days 1–45. A 00:00 checkpoint belongs to the day that just ended, as in `queue_at`.

## Consequences

- The API changes from 0–44 to 1–45, and any mock fixtures that use day numbers change with it.
- Code that converts a timestamp to a day number must follow this rule. Write it in one helper rather than redoing the arithmetic in each place.
- Longer or shorter datasets scale the split boundaries in proportion, still counting from 1.
