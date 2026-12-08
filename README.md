# EvalForge

**An open-source, human-first LLM evaluation framework built with Python.**

Evaluate, benchmark and compare AI-generated chat responses using structured human feedback, configurable evaluation rubrics and reproducible testing workflows.

![Status](https://img.shields.io/badge/status-early%20development-orange)
![Language](https://img.shields.io/badge/language-Python-blue)
![Evaluation](https://img.shields.io/badge/evaluation-human--first-teal)
![Architecture](https://img.shields.io/badge/architecture-multi--tenant-blueviolet)

> **Project status:** Early development. The architecture and roadmap below describe the intended implementation, not currently available functionality.

## Overview

EvalForge is an open-source AI evaluation harness focused on evaluating the quality, accuracy, reliability and consistency of large language model (LLM) responses.

The project starts with human evaluation to establish structured, human-reviewed benchmarks before introducing automated evaluation, semantic similarity and LLM-as-a-Judge techniques.

It is designed for AI engineers, researchers, software development teams and organizations building reliable AI applications.

## Objectives

- Evaluate and compare responses from multiple frontier AI models.
- Establish reusable, human-reviewed AI evaluation datasets.
- Support transparent and reproducible LLM benchmarking.
- Measure response quality and identify AI reliability gaps.
- Support collaborative evaluation across organizations and teams.
- Establish a foundation for future automated evaluation and AI reliability research.

## Planned Core Features

| Feature | Description |
| --- | --- |
| Human evaluation | Structured manual assessment of AI-generated responses. |
| Multi-model support | Provider-independent integration with frontier LLM APIs. |
| Multi-tenancy | Isolated organizational workspaces, configurations and evaluation data. |
| Team collaboration | Multiple team members, role-based permissions and evaluation assignments. |
| Blind evaluation | Hide model identities and randomize response order to reduce bias. |
| Custom evaluation rubrics | Configurable criteria, scoring definitions, weights and acceptance thresholds. |
| Multiple evaluators | Independent assessments, disagreement detection and reviewer adjudication. |
| Dataset management | Reusable prompts, conversation histories and optional reference answers. |
| Model benchmarking | Compare response quality, latency, token usage and estimated API costs. |
| Evaluation reporting | Traceable results, score distributions and model comparisons. |

## Human Evaluation

Human evaluation is the starting point of the project. Evaluators assess AI-generated responses against predefined criteria rather than relying exclusively on another AI model to determine response quality.

### Default evaluation dimensions

| Dimension | Description |
| --- | --- |
| Correctness | Factual, mathematical and technical accuracy. |
| Relevance | Alignment with the user's question or objective. |
| Completeness | Coverage of applicable requirements. |
| Instruction following | Compliance with explicit instructions and constraints. |
| Reasoning | Logical consistency and support for conclusions. |
| Clarity | Readability, structure and precision. |
| Context retention | Appropriate use of relevant conversation history. |
| Groundedness | Support for material claims and avoidance of fabrication. |

The proposed default scoring scale is 1–5, with separate options for non-applicable and unverifiable criteria. Rubrics will be configurable and versioned to preserve historical evaluation results.

Pointwise evaluation will be implemented first, followed by pairwise comparison. Multiple independent evaluations of the same response will be preserved to support agreement measurement and review.

## High-Level Architecture

```mermaid
flowchart TD
    U[Users and Web Interface] --> A[Authentication and Authorization]
    A --> T[Tenant Context and Access Control]
    T --> P[Projects and Team Management]
    P --> D[Datasets and Test Cases]
    P --> R[Versioned Evaluation Rubrics]
    D --> E[Evaluation Runner]
    E --> M[Model Adapters]
    M <--> F[External Frontier Model APIs]
    M --> S[Model Responses]
    S --> H[Human Evaluation Engine]
    R --> H
    P --> H
    H --> V[Independent Scores and Review]
    V --> B[Reporting and Benchmarking]
    P --> DB[(Tenant-Isolated PostgreSQL)]
    D --> DB
    R --> DB
    S --> DB
    V --> DB
    DB --> B
```

The proposed architecture uses a modular Python application and a shared PostgreSQL database with tenant-scoped authorization and row-level security. Each user may belong to multiple tenants, and each response may be independently evaluated by multiple team members.

## Target Model Providers

| Provider | Model family | Status |
| --- | --- | --- |
| OpenAI | GPT | Planned |
| Anthropic | Claude | Planned |
| Google | Gemini | Planned |
| Additional providers and local models | Extensible adapters | Future |

Model identifiers and execution parameters will be configurable. Access to commercial models will require appropriate API credentials and may incur provider charges.

## Proposed Technology Stack

| Layer | Technology |
| --- | --- |
| Language | Python |
| Backend | FastAPI |
| Database | PostgreSQL |
| ORM and migrations | SQLAlchemy, Alembic |
| Data validation | Pydantic |
| Web interface | Jinja2, HTMX |
| Model integration | Provider SDKs |
| Testing | Pytest |
| Deployment | Docker Compose |

## Development Roadmap

- [ ] Phase 1 — Multi-tenant foundation, authentication and team management
- [ ] Phase 2 — Dataset management, model adapters and response collection
- [ ] Phase 3 — Human evaluation, versioned rubrics and independent scoring
- [ ] Phase 4 — Reporting, evaluator agreement and human-reviewed benchmark datasets
- [ ] Phase 5 — Deterministic and semantic evaluation
- [ ] Phase 6 — LLM-as-a-Judge, judge calibration and human-versus-AI evaluation research

## Use Cases

- AI chatbot evaluation and quality assurance
- Frontier LLM benchmarking and model selection
- Multi-turn conversation evaluation
- Prompt testing and regression testing
- AI application reliability assessments
- Human feedback dataset creation
- Research into evaluator consistency and automated judge reliability

## Getting Started

The project is currently in its initial development phase. Installation instructions, configuration examples and sample datasets will be added with the first runnable release.

## Security and Responsible Evaluation

Tenant data isolation, secure API credential handling and evaluation traceability are foundational design requirements. Private prompts, customer responses and evaluation datasets must not be published without authorization.

Human evaluations may contain bias and disagreement. Benchmark reports should disclose their methodology, sample size, rubric version, evaluator coverage and relevant limitations. Human-reviewed scores should not automatically be treated as objective ground truth.

## Contributing

Contributions, architectural feedback and discussions are welcome. Areas of interest include human evaluation methodologies, scoring rubrics, LLM integrations, benchmark datasets and AI reliability research.

Open a GitHub issue to propose a feature, report a problem or discuss an evaluation methodology before starting substantial changes.

## License

The intended license is MIT. A LICENSE file will be added to formalize the open-source licensing terms.

## About

Initiated by **Farhan Munir** as an open-source AI engineering and reliability research initiative associated with [FAMRO LLC](https://famro-llc.com/).

The project aims to advance practical AI evaluation, transparent LLM benchmarking and dependable production AI systems through open-source engineering and reproducible research.
