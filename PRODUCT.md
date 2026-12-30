# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

Engineering teams who need to understand repository security findings and turn them into reviewable fixes without assembling and maintaining a separate scanning toolchain.

## Product Purpose

ReVAMP (Repository Vulnerability Assessment & Monitoring Platform) connects to GitHub repositories, runs security analysis, consolidates the results, and helps developers move from a finding to a verified patch. Success means a visitor understands that workflow and chooses to connect a repository or inspect the interactive product demonstration.

## Positioning

The central promise is verified remediation: not another list of alerts, but a path from detection to a minimal, reviewable change backed by deterministic checks.

## Operating Context

Users authenticate with GitHub, select a repository and branch, run scans, review severity-ranked findings, inspect code, and return to previous scan results. AI-generated fixes remain subject to developer review. Verification uses local syntax, guardrail, and custom-rule checks; an external Semgrep verification gate is optional.

## Capabilities and Constraints

- GitHub OAuth and repository/branch selection.
- Automatic language detection and parallel security scanning.
- Semgrep, Bandit, ESLint Security, and optional CodeQL integrations are present in the codebase; availability depends on the deployed scanner configuration.
- Findings are normalized, deduplicated, severity-ranked, and retained in scan history.
- AI-assisted patches are reviewed through diffs and deterministic verification rather than presented as automatically safe to merge.
- Existing percentages, scan-time promises, customer results, and rule-count claims are not approved unless separately verified.

## Brand Commitments

Use the existing ReVAMP name and its Repository Vulnerability Assessment & Monitoring Platform meaning. The product voice should be direct, technically credible, and oriented toward engineering work.

## Evidence on Hand

The running application, scanning and remediation backend, current landing-page copy, and interactive finding/patch scenarios are the available proof. No approved customer logos, testimonials, independent benchmarks, or quantified outcome claims are on hand; future work must not fabricate them.

## Product Principles

1. Show the path from finding to fix, not just detection claims.
2. Make verification visible and keep developer review explicit.
3. Prefer concrete product evidence over unsupported marketing numbers.
4. Keep the GitHub-to-scan workflow simple and legible.
