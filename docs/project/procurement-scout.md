# BAAABS procurement scout — state-aware search

The daily Buy Scout should discover opportunities that close actual gaps between the current and desired project states, not simply cheap equipment.

## Inputs (refresh from the default branch every run)

- [Sound equipment inventory](sound-equipment-inventory.md): confirmed owned quantities, intermediate target quantities and remaining gaps.
- [Project documentation](README.md) and [design invariants](../../AGENTS.md): current project direction and superseded assumptions.
- [Structure and transport](structure-and-transport.md) and [current structural tracker](../../site/structural/index.html): approved constraints, conceptual design and outstanding engineering questions.
- [Exterior panels](exterior-panels.md): material direction.
- [Camp formation](camp-formation.md): camp requirements.
- [Project cost ledger](../../site/costs/ledger.json): recorded spending; not proof of complete inventory.

Use confirmed acquisitions and owner-approved requirements ahead of modeled geometry, old listings or preliminary designs. Do not assume an unrecorded item is absent. If the repository cannot be read or current and desired quantities cannot be reconciled, disclose that uncertainty and avoid confident purchase recommendations. For domains without a maintained inventory/target, distinguish verified facts from unknowns and do not fabricate a shopping list.

## Candidate selection

For each candidate, identify the domain, exact model/material, current state, target state, quantity gap, and the gap it would close. Prefer exact matches, compatibility, complete working packages, local pickup in Puget Sound, reclaimed materials, donations and exceptional secondhand deals. Compare realistic used-market values and all-in cost, including shipping, tax, auction premiums, missing accessories and likely repair costs. Apply the project's frugal winter procurement posture. Do not pad the digest.

Suppress satisfied requirements, incompatible equipment, generic cheap gear with no defined role, acquired or stale listings and duplicates unless a material change makes them relevant. An optional expansion must be labeled as such and justified against existing equipment. Do not recommend items for conceptual structural or electrical designs as fabrication-ready.

Preserve the existing scout's scope exclusions (including donor buses, poofers and dedicated flame-effect components) and any stricter existing rules. Do not contact sellers, bid, buy or change the project's design. Report source links, verified availability or auction closing time, condition, asking/all-in price, location, relevant gap and value rationale. If no strong matches remain, say so succinctly in the existing daily digest.

## Delivery

This document is a repository-side instruction source for the existing daily BAAABS Buy Scout. It does not install or schedule a second scout, and editing this file alone does not change the local automation. The existing scheduler should read this file and its linked inputs at runtime while preserving its delivery settings.
