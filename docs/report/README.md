# MuleGraph — Project Report Outline

**Course:** Industrial Oriented Mini Project (22CS383)  
**Target length:** 40–60 pages  
**Team:**
- **Md Muzaffar** — ML, GraphSAGE + XGBoost, SHAP, Tracing, Experiments (Chapters 1, 2 [GNNs/AMLworld], 5 [ML], 7, 8)
- **Battula Saharsha** — Simulator, Data Contracts, PostgreSQL, FastAPI, Replay, Docker (Chapters 2 [UPI/NPCI/RBI], 3, 4 [Arch/DFD/ER/Deploy], 5 [Sim/Backend/Replay])
- **Bhanu Teja Gupta Vuppu** — React Dashboard, Baselines, Reason Templates, Testing (Chapters 2 [Explainability], 4 [UML/User Flow], 5 [Frontend/Baselines], 6, References & Appendices)

## Chapter Plan

| Chapter | Title | Owner | Key Sources |
| --- | --- | --- | --- |
| 1 | Introduction | Muzaffar | `01 PRD`, abstract, problem statement, research question |
| 2 | Literature Survey & Domain Context | All (Saharsha: UPI, NPCI, RBI MuleHunter.AI) | NPCI UPI stats, RBI Annual Report, PyG/XGBoost/SHAP/AMLworld papers |
| 3 | System Analysis | Saharsha | `01 PRD`, `02 SRS` (FR/NFR tables, feasibility, constraints) |
| 4 | System Design | Saharsha + Bhanu | `03 Architecture`, `06 Protocol and data`, `11 Engineering diagrams` |
| 5 | Implementation | All (each person's own modules) | `04 TRD`, `docs/report-notes/<name>.md` |
| 6 | Testing | Bhanu | `09 Test plan`, `tests/`, CI logs |
| 7 | Results & Discussion | Muzaffar | `results/e1..e6.json`, MLflow runs |
| 8 | Conclusion & Future Scope | Muzaffar | Team report notes, blind-spot motivation for federated learning |
| — | References & Appendices | Bhanu | `06 Protocol and data`, citations, dataset stats |

## Saharsha's Drafts

- [`ch02_saharsha_upi_context.md`](ch02_saharsha_upi_context.md) — UPI fraud, NPCI statistics, RBI MuleHunter.AI context
- [`ch03_system_analysis.md`](ch03_system_analysis.md) — Functional & non-functional requirements, constraints, feasibility
- [`ch04_system_design_saharsha.md`](ch04_system_design_saharsha.md) — Architecture, DFD L0/L1, ER schema, deployment
- [`ch05_implementation_saharsha.md`](ch05_implementation_saharsha.md) — Simulator, taint ledger, FastAPI backend, replay, Docker
