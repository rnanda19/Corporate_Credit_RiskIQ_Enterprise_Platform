# System Architecture - Corporate Credit Risk IQ

![System architecture](architecture/system_architecture.svg)

The platform follows the layered pattern large banks use for credit-risk analytics: a **medallion data platform**
(bronze → silver → gold → features), a **governed model factory** under model-risk management (SR 26-2, the US
interagency model risk guidance that replaced SR 11-7 in April 2026, and the UK PRA SS1/23 principles),
**containerised scoring APIs (application programming interfaces) on Kubernetes**, an **MLOps layer** (MLflow model
registry, Prefect orchestration), an **AI-agent layer** (Model Context Protocol), and an **executive reporting layer**,
with CI/CD (continuous integration / continuous delivery), observability and security controls across every layer.
Views use the C4 approach (Context → Containers → Deployment).

**Built** = implemented and tested in this repository. **Target state** = what an institution adds in production;
dashed in the diagram and listed in [Built vs target state](#9-built-vs-target-state).

---

## 1. Context (C4 level 1)

```mermaid
flowchart LR
    classDef ext fill:#1e3a5f,stroke:#38bdf8,color:#e0f2fe
    classDef core fill:#2e1065,stroke:#a78bfa,color:#ede9fe
    classDef user fill:#422006,stroke:#facc15,color:#fef9c3
    LOM[("US listed-company dataset<br/>Lombardo et al. 2022 · CC-BY-4.0")]:::ext
    SBA[("SBA 7(a) loan files<br/>data.sba.gov · public domain")]:::ext
    PLAT["Corporate Credit Risk IQ<br/>PD · rating scale · IFRS 9/CECL ECL ·<br/>early warning · LGD · capital and stress"]:::core
    CRO(["Credit risk and finance teams"]):::user
    COM(["Risk committees<br/>credit · provision · capital"]):::user
    MRM(["Model risk management<br/>validators · auditors"]):::user
    AGT(["AI assistants<br/>Claude · Copilot · in-house LLMs"]):::user
    SYS(["Loan origination and<br/>general ledger (target)"]):::user
    LOM --> PLAT
    SBA --> PLAT
    PLAT -->|reports in 6 formats| COM
    PLAT -->|scores · grades · alerts · LGD · capital| CRO
    PLAT -->|model cards · findings · registry| MRM
    PLAT -->|MCP tools, read-only| AGT
    PLAT -.->|real-time scoring APIs| SYS
```

## 2. Containers (C4 level 2)

```mermaid
flowchart TB
    classDef data fill:#1e3a5f,stroke:#38bdf8,color:#e0f2fe
    classDef model fill:#2e1065,stroke:#a78bfa,color:#ede9fe
    classDef serve fill:#064e3b,stroke:#34d399,color:#d1fae5
    classDef ops fill:#4a1d2e,stroke:#f472b6,color:#fce7f3
    classDef rep fill:#422006,stroke:#facc15,color:#fef9c3
    subgraph DATA[Data platform - medallion]
        BR[Bronze<br/>raw + SHA-256 manifest]:::data --> SI[Silver<br/>DQ rules]:::data --> GO[Gold<br/>data contract]:::data --> FE[Feature store<br/>drift baseline]:::data
    end
    subgraph MF[Model factory - notebooks 01-05 per business problem]
        BP1[BP1 PD]:::model --> BP2[BP2 rating scale]:::model
        BP2 --> BP3[BP3 IFRS 9 / CECL]:::model
        BP2 --> BP4[BP4 early warning]:::model
        BP2 --> BP6[BP6 capital and stress]:::model
        BP5[BP5 real-loan LGD]:::model --> BP3
        BP5 --> BP4
        BP5 --> BP6
    end
    subgraph SRV[Serving - Kubernetes]
        ING[Ingress · TLS · rate limit]:::serve --> S1["/score BP1"]:::serve & S2["/rate BP2"]:::serve & S4["/alert BP4"]:::serve & S5["/lgd BP5"]:::serve & S6["/capital BP6"]:::serve
    end
    subgraph OPS[MLOps and observability]
        PF[Prefect flow<br/>34 notebooks]:::ops
        ML[(MLflow registry<br/>champion / conditional)]:::ops
        PR[Prometheus<br/>4 alert rules]:::ops --> GF[Grafana dashboard]:::ops
    end
    MCP[MCP server<br/>10 read-only tools]:::serve
    subgraph REP[Reporting]
        R6[Executive report per BP<br/>6 formats]:::rep --> RU[Executive rollup]:::rep --> PG[GitHub Pages site]:::rep
    end
    FE --> MF
    PF -. runs .-> MF
    MF --> ML
    MF --> SRV
    MF --> R6
    SRV -- /metrics --> PR
    MCP -- X-API-Key --> ING
    RU --> MCP
```

## 3. Layers and where they live

| Layer | What it does | Repository location |
|---|---|---|
| Sources | Public US listed-company bankruptcy data; SBA (Small Business Administration) 7(a) loan-level losses | `raw_datasets/` (never committed) |
| Bronze | Raw files kept unchanged, each with a SHA-256 fingerprint and provenance record | `governance/bronze_manifest.json`, `governance/data_provenance_log.csv` |
| Silver | Cleaning and conformance under data-quality rules; every correction logged | `config/dq_rules.json`, `governance/correction_register.csv` |
| Gold | Certified obligor-year table under a data contract; BCBS 239 scorecard | `config/data_contract.json`, `governance/dq_scorecard.json` |
| Features | Ratios, Altman Z, year-on-year changes; drift baseline | `src/ccr_data/pipeline.py`, `governance/drift_baseline_train.json` |
| Model factory | Six business problems × five notebooks: frozen policy → model → validation on a sealed out-of-time split → packaging → report | `BP1_*` … `BP6_*`, `src/ccr_model/` |
| Governance | Model inventory, findings with owners and dates, policy change log, evidence ledger, test-split access log | `governance/` |
| Serving | Five FastAPI services; API key; Prometheus metrics; results identical to the validated notebooks | `services/` |
| Platform | Kustomize base + production overlay: Deployments, Services, HPA, PDB, NetworkPolicy, Ingress | `deploy/k8s/` |
| Observability | Prometheus scrape config and alert rules; Grafana provisioning and dashboard | `deploy/observability/`, `docker-compose.yml` |
| MLOps | MLflow registration from the governance feeds; Prefect flow over all notebooks | `mlops/`, `orchestration/` |
| AI agents | MCP server: tools over the governed APIs and validated results | `agents/` |
| Reporting | One feed per BP → Word, Excel, PowerPoint, PDF, interactive HTML, Power BI; rollup; Pages site | `BP*/reports/`, `99_Executive_Rollup/`, `src/reporting/`, `scripts/build_site.py` |
| CI/CD | Quality, tests, notebooks, infrastructure validation, containers, security, release, Pages | `.github/workflows/` |

## 4. Model dependency chain

| From | To | What flows |
|---|---|---|
| BP1 PD (probability of default) | BP2 rating scale | Company PDs → 10 calibrated grades |
| BP2 rating scale | BP3, BP4, BP6 | Grade PDs for provisions, watch list and capital |
| BP5 real-loan LGD (loss given default) | BP1, BP3, BP4, BP6 | 55.8% long-run LGD for loss and provision figures; 60.1% downturn LGD for advanced-IRB (internal ratings-based) capital |
| All BPs | Executive rollup, MLflow, Pages, README | Saved feeds; nothing is re-estimated; the chain is checked for consistency |

Every link is fingerprinted: a downstream model records the SHA-256 of the upstream policy, data version and model
content, and refuses to run if they change without a logged re-freeze.

## 5. Deployment view

```mermaid
flowchart LR
    classDef k fill:#0c2a4a,stroke:#326ce5,color:#dbeafe
    classDef p fill:#064e3b,stroke:#34d399,color:#d1fae5
    classDef o fill:#4a1d2e,stroke:#f472b6,color:#fce7f3
    U([Clients · AI agents]) -->|HTTPS| IN[ingress-nginx<br/>TLS · 50 req/s]:::k
    subgraph NS[namespace credit-risk · pod security restricted · default-deny NetworkPolicy]
        IN --> D1[bp1-scoring<br/>3 pods · HPA 2-10]:::p
        IN --> D2[bp2-rating<br/>3 pods · HPA 2-10]:::p
        IN --> D4[bp4-alerts<br/>3 pods · HPA 2-10]:::p
        IN --> D5[bp5-lgd<br/>3 pods · HPA 2-10]:::p
        IN --> D6[bp6-capital<br/>3 pods · HPA 2-10]:::p
        SEC[(Secret ccr-api-key)]:::k -.-> D1 & D2 & D4 & D5 & D6
    end
    MON[monitoring namespace<br/>Prometheus · Grafana]:::o -->|scrape /metrics| D1 & D2 & D4 & D5 & D6
```

| Service | Port | Main endpoint | p95 latency, notebook 04 (limit 50 ms) |
|---|---|---|---|
| BP1 PD scoring | 8000 | `POST /score` | 12.9 ms |
| BP2 rating | 8001 | `POST /rate` | 12.5 ms |
| BP4 early warning | 8004 | `POST /alert` | - |
| BP5 LGD | 8005 | `POST /lgd` | 44.2 ms |
| BP6 capital | 8006 | `POST /capital` | 8.2 ms |

Pods run as user 10001 with a read-only root filesystem, all Linux capabilities dropped, seccomp `RuntimeDefault`,
CPU/memory requests and limits, liveness/readiness probes on `/health`, and Prometheus scrape annotations.
Validated in CI with `kustomize build | kubeconform -strict` for Kubernetes 1.31.

## 6. MLOps and AI-agent flows

```mermaid
sequenceDiagram
    autonumber
    participant A as AI assistant
    participant M as MCP server (agents/)
    participant I as Ingress (TLS)
    participant S as bp6-capital service
    participant P as Prometheus
    A->>M: capital_requirement(obligor, EAD, grade)
    M->>I: POST /capital + X-API-Key
    I->>S: forward (rate-limited)
    S->>S: validate input · IRB formula · scenarios
    S-->>M: RWA, capital, model id, policy hash
    P->>S: scrape /metrics (requests, latency)
    M-->>A: result + governance status (never a credit decision)
```

| Step | Tool | Output |
|---|---|---|
| Run the pipeline | `python orchestration/pipeline_flow.py` (Prefect) | 34 notebooks in dependency order; executed copies in `orchestration/runs/` |
| Register models | `python mlops/register_models.py` (MLflow) | 6 registered models; alias `champion` (validated) or `conditional` |
| Serve | `docker compose up` or `kubectl apply -k deploy/k8s/overlays/production` | 5 APIs + monitoring |
| Use from agents | `python agents/mcp_server.py` | 10 read-only tools, 1 resource, 1 prompt |

## 7. CI/CD and supply chain

```mermaid
flowchart LR
    classDef g fill:#14532d,stroke:#4ade80,color:#dcfce7
    classDef s fill:#4a1d2e,stroke:#f472b6,color:#fce7f3
    classDef r fill:#1e3a5f,stroke:#38bdf8,color:#e0f2fe
    PR([push / pull request]) --> Q[quality<br/>black · isort · flake8 · mypy]:::g & T[tests<br/>Python 3.11 · 3.13]:::g & N[notebook syntax]:::g & IN[infrastructure<br/>compose · kubeconform · promtool]:::g & C[5 containers<br/>build · /health · /metrics]:::g
    PR --> SC[CodeQL · Trivy · pip-audit<br/>SBOM · dependency review]:::s
    TAG([tag v1.2.3]) --> IMG[GHCR images<br/>SBOM + provenance]:::r --> SIGN[cosign keyless sign<br/>attest-build-provenance]:::r --> SCAN[Trivy image scan]:::r --> REL[GitHub Release<br/>k8s bundle + SBOM]:::r
    MAIN([push to main]) --> PAGES[GitHub Pages<br/>site from rollup feeds]:::r
    WEEK([weekly]) --> SCORE[OpenSSF Scorecard]:::s & AUD[pip-audit · CodeQL]:::s
```

## 8. Cloud reference architecture (target state)

The repository runs on any conformant Kubernetes. In a bank's cloud landing zone the same components map to managed
services; the containers, manifests and workflows do not change.

| Capability | In this repository | Azure | AWS | Google Cloud |
|---|---|---|---|---|
| Container platform | Kustomize manifests | AKS (Azure Kubernetes Service) | EKS (Elastic Kubernetes Service) | GKE (Google Kubernetes Engine) |
| Registry | GHCR, signed | Azure Container Registry | ECR (Elastic Container Registry) | Artifact Registry |
| API gateway and identity | Ingress + API key | API Management + Entra ID (OAuth 2.0) | API Gateway + Cognito / IAM | Apigee + Cloud IAM |
| Secrets | Kubernetes Secret | Key Vault (CSI driver) | Secrets Manager | Secret Manager |
| Data lake (medallion) | Parquet on disk | ADLS Gen2 + Databricks / Fabric | S3 + Glue / EMR | Cloud Storage + BigQuery |
| Orchestration | Prefect | Prefect / Azure Data Factory | Prefect / MWAA (managed Airflow) | Prefect / Cloud Composer |
| Model registry | MLflow (SQLite) | Azure ML / Databricks MLflow | SageMaker Model Registry | Vertex AI Model Registry |
| Monitoring | Prometheus + Grafana | Azure Monitor managed Prometheus + Managed Grafana | Amazon Managed Prometheus + Grafana | Managed Service for Prometheus |
| Reporting | 6 formats + Pages | Power BI service | QuickSight | Looker |

```mermaid
flowchart LR
    classDef az fill:#0b2e59,stroke:#3b9bff,color:#e0efff
    USR([Users · agents]) --> APIM[API Management<br/>OAuth 2.0 · Entra ID]:::az --> AKS[AKS<br/>5 scoring services · HPA]:::az
    AKS --> KV[(Key Vault)]:::az
    ACR[(Container Registry<br/>signed images)]:::az --> AKS
    LAKE[(ADLS Gen2<br/>bronze · silver · gold)]:::az --> DBX[Databricks / Prefect<br/>34 notebooks]:::az --> MLR[(MLflow registry)]:::az
    MLR --> AKS
    AKS --> MON[Managed Prometheus<br/>Managed Grafana]:::az
    DBX --> PBI[Power BI service<br/>executive reports]:::az
```

## 9. Built vs target state

| Area | Built in this repository | Production target state |
|---|---|---|
| Data | Medallion pipeline on public data with data contract and DQ scorecard | Feeds from the bank's core lending, exposure and default systems |
| Models | 6 models, 66 of 73 frozen criteria met; 3 validated, 3 accepted with conditions | Independent validation and approval; remediation of the 7 open criteria |
| Serving | 5 services on Kubernetes: HPA, PDB, NetworkPolicy, TLS ingress, API key, restricted pod security | API gateway with OAuth 2.0; secrets from a vault; multi-region failover |
| Observability | Prometheus metrics and 4 alert rules, Grafana dashboard; model monitoring in the notebooks | Alertmanager paging to on-call; distributed tracing (OpenTelemetry); scheduled monitoring jobs |
| MLOps | MLflow registry with governance aliases; Prefect flow over all notebooks | Managed registry and scheduler; approval workflow tied to the findings register |
| AI agents | MCP server, 10 read-only tools over the governed APIs | Enterprise identity per agent; audit log of tool calls |
| CI/CD and security | CodeQL, Trivy, pip-audit, SBOM, Scorecard, Dependabot, signed images with provenance | Admission control that only runs signed images (e.g. Kyverno / Sigstore policy controller); staged environments |
| Reporting | 7 report sets in 6 formats, identical numbers; live site on GitHub Pages | Power BI service on the provided tables; scheduled distribution |
| Regulation | Basel IRB, IFRS 9, CECL (ASC 326), SR 26-2 / PRA SS1/23-style governance | US credit-risk regulatory capital is standardised; IRB figures serve internal capital and pricing |

*Public academic and government data - not any institution's book or numbers.*

Abbreviations: PD probability of default · LGD loss given default · ECL expected credit loss · IFRS 9 International
Financial Reporting Standard 9 · CECL Current Expected Credit Loss · ASC 326 Accounting Standards Codification 326 ·
IRB internal ratings-based · RWA risk-weighted assets · EAD exposure at default · CET1 Common Equity Tier 1 · HPA
Horizontal Pod Autoscaler · PDB PodDisruptionBudget · MCP Model Context Protocol · SBOM software bill of materials ·
GHCR GitHub Container Registry · TLS Transport Layer Security · OAuth Open Authorization · BCBS 239 Basel Committee
principles for risk data aggregation · DQ data quality · PRA Prudential Regulation Authority.
