# Security policy

## Supported versions
| Version | Supported |
|---|---|
| 1.x (main) | ✅ security fixes |

## Reporting a vulnerability
Please **do not open a public issue**. Use GitHub's private reporting: **Security → Report a vulnerability** on this
repository. You will get an acknowledgement within 5 working days and a fix or a documented decision within 30 days.

## What protects this platform
| Layer | Control |
|---|---|
| Code | CodeQL (security-extended) on every push and pull request; flake8/mypy; pre-commit with gitleaks secret scanning |
| Dependencies | pip-audit on every requirements file, weekly; Dependabot for pip, GitHub Actions and base images; dependency review on pull requests |
| Repository | Trivy scan for vulnerabilities, secrets and misconfiguration; OpenSSF Scorecard; third-party actions pinned (Trivy by commit) |
| Containers | non-root user 10001, read-only root filesystem, all Linux capabilities dropped, seccomp RuntimeDefault, one process per container |
| Supply chain | release images signed keylessly with Sigstore cosign, SLSA build provenance attested, SBOM (software bill of materials) attached |
| Runtime | `X-API-Key` on every scoring endpoint (constant-time comparison); TLS at the Kubernetes ingress; default-deny NetworkPolicy; rate limit 50 requests/s |
| Data | raw and derived data never committed; no obligor identifiers in any report; SHA-256 lineage for data, policies and models |

## Accepted advisories
Advisories with **no fixed release** that were assessed and accepted. Each is ignored by name only (`.trivyignore`,
`pip-audit --ignore-vuln`) and re-checked whenever Dependabot proposes an upgrade.

| Advisory | Package | Why it does not apply here | Reviewed |
|---|---|---|---|
| CVE-2026-92786 | lightgbm ≤ 4.7.0 | Needs a crafted model file. Services load only this repository's own model files, fingerprinted with SHA-256 and baked into a read-only image. | 2026-12-27 |
| CVE-2026-137940 | pillow 13.0.0 (indirect) | Needs `ImageMath` on a crafted TIFF. No image is ever read or processed. | 2026-12-27 |

**Removed instead of accepted:** orjson 3.13.0 (four advisories, no fixed release, reachable from request data).
The services now answer with FastAPI's standard JSON response; orjson comes back when a fixed version is released.
