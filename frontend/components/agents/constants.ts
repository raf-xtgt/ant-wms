/**
 * Below this, an agent's own answer is not good enough to hand over unread and
 * the row earns a `NeedsReviewBadge`.
 *
 * On a 0–1 scale. Agents do not agree on units — the Data Engineer Agent
 * reports 0–1, the Putaway Planner persists 0–100 — so normalise at the call
 * site rather than keeping a second threshold.
 */
export const REVIEW_CONFIDENCE = 0.7
