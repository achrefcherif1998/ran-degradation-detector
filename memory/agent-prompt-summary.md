---
name: agent-prompt-summary
description: Summary of the coding agent prompt for RAN Degradation Detector project
metadata:
  node_type: memory
  type: reference
  originSessionId: 11f8bf51-d93e-4ce3-8575-ea5820b76d72
  modified: 2026-12-15T15:40:40.104Z
---

The agent prompt defines a senior data engineer role building a portfolio project called `ran-degradation-detector` from scratch. Key components:

**Project Scope:** Synthetic 4G/5G KPI generator, rules-based degradation detection engine, MongoDB store, FastAPI service, and Streamlit dashboard running in Docker Compose.

**Domain Requirements:** Radio network optimization focus (VoLTE, 5G NSA, interference, handover tuning). KPI relationships must be physically plausible with self-explanatory detection in RAN terms.

**Milestones:** 8 phases from skeleton → ML comparison, working one milestone at a time with acceptance criteria.

**Technical Stack:** Python 3.11, NumPy/pandas, MongoDB 7 time-series, FastAPI, Streamlit, Docker Compose, pytest/ruff CI.

**Data Model:** 40 sites, 200 LTE cells, 80 NR cells with detailed topology, PCI assignments, neighbor relations, coastal geometry.

**Detection Types:** interference_drift, step_change, congestion, handover_cluster, coverage_hole with independent match scores.

**Key Rules:** No encoding detection rules into generator, reproducibility via seeds, physical relationship-based KPI symptoms.

**Repository Structure:** Docker-first development with clear separation of concerns (sim, detect, api, eval modules).

The prompt expects me to start with milestone 0: repository skeleton and documentation before any code.

[[project-structure]]
