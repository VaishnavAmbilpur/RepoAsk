# RepoAsk

> Paste any public GitHub URL. Ask questions in plain English. Get verified answers with source citations and diagrams.

---

## What Is RepoAsk

Developers spend most of their time reading code, not writing it. A new repository has thousands of files and no clear entry point.

Existing tools do not solve this:
- **GitHub search** — Finds files but does not explain connections.
- **README files** — Go stale. Cover only the surface.
- **ChatGPT / Copilot** — Do not have full codebase context. Hallucinate file names.

RepoAsk solves this in 4 steps:
1. Shallow-clone the repository.
2. Split code into language-aware chunks (18+ languages).
3. Generate vector embeddings.
4. Answer questions with a RAG pipeline that retrieves, synthesizes, and verifies every citation.

Each answer is a formatted document with a title, short-answer callout, Mermaid diagrams, and clickable source links to real files.

---

## Why This Architecture

| Decision | Rationale |
|----------|-----------|
| **OpenRouter only** | Single API for 100+ models. Free-tier models. Swap by changing one env variable. |
| **LangGraph state machine** | Typed state between 3 deterministic nodes. Easy to debug and extend. |
| **Hybrid search (Vector + BM25)** | Vector finds semantic matches. BM25 catches exact identifiers. Score: 60% cosine + 40% BM25. |
| **SQLite / Turso (no vector DB)** | 450 chunks per repo. Brute-force cosine completes in under 50 ms. No extra infra needed. |
| **FastEmbed in-process** | 33 MB model. 384 dimensions. CPU only. 450 chunks embed in under 10 seconds. |
| **AST-aware chunking** | Splits at function and class boundaries. No arbitrary mid-function breaks. |
| **ASD-STE100 constraints** | 13 rules in the system prompt. Consistent, scannable answers from any LLM. |
| **Citation verification** | Every file path checked against the database. Invalid citations removed. No dead links. |

---

## Architecture

```mermaid
flowchart TD
    Browser["Browser SPA\nReact 18 + Tailwind + Mermaid"] -->|"HTTP / SSE"| Backend

    subgraph Backend["FastAPI Backend"]
        main["main.py\nRoutes"]
        ingest["ingest.py\nClone and Index"]
        ask["ask.py\nSearch and Verify"]
        graph["graph.py\nLangGraph Workflow"]
        db["db.py\nSQLite / Turso"]
        main --> ingest
        main --> ask
        ask --> graph
        ingest --> db
        ask --> db
    end

    Backend -->|"Clone"| GitHub["GitHub"]
    Backend -->|"LLM + Embeddings"| OpenRouter["OpenRouter API"]
    Backend -->|"SQL"| Turso["Turso Cloud DB"]
```

---

## User Flow

```mermaid
flowchart TD
    S1["Screen 1: Paste GitHub URL"] -->|"POST /api/v1/repos"| S2["Screen 2: 5-Step Progress Checklist"]
    S2 -->|"navigate to /repo/id"| S3["Screen 3: Empty Workspace\n3 suggestion chips"]
    S3 -->|"POST /repos/id/ask (SSE)"| S4["Screen 4: Thinking then Answer Document"]
```

**AnswerView** uses a 3-column layout:
- **Left sidebar (240 px)** — Question history. Collapsible.
- **Center column (flex)** — Answer document. Preview/Markdown toggle. Copy and Download .md.
- **Right sidebar (280 px)** — Table of contents. Source file links to GitHub.

---

## AI Pipeline

RepoAsk uses **LangChain** and **LangGraph** together. Each has a distinct role.

### Role of LangChain (Tools)

LangChain provides the building blocks:
- **Text Splitter** — `RecursiveCharacterTextSplitter.from_language()`. Splits at function and class boundaries. 18+ languages. Chunk size: 900, overlap: 120.
- **LLM Client** — `ChatOpenAI` pointed at OpenRouter. Controls timeout, temperature, max tokens.
- **Embedding Model** — Converts text into 384-dimension vectors.
- **Prompt Templates** — Structures system prompt (ASD-STE100 rules) and user prompt (context + question).

LangChain does not control execution order. It is a toolkit.

### Role of LangGraph (Control Flow)

LangGraph defines a `StateGraph` that runs the pipeline as a state machine. Each node is a function. Typed state (`RepoAskState`) flows between nodes.

```mermaid
stateDiagram-v2
    [*] --> retrieve_node
    retrieve_node --> evaluate_retrieval
    evaluate_retrieval --> synthesize_node : Sufficient context
    evaluate_retrieval --> follow_imports : Insufficient context
    follow_imports --> synthesize_node
    synthesize_node --> verify_node
    verify_node --> [*]
```

**Why LangGraph over plain function calls?**
- Typed state contract enforced at compile time.
- Add nodes or conditional edges without rewriting existing code.
- Debug by logging state after each transition.

### How They Work Together

```mermaid
flowchart LR
    subgraph LangChain["LangChain (Tools)"]
        A["Text Splitter"]
        B["Embedding Model"]
        C["ChatOpenAI via OpenRouter"]
        D["Prompt Templates"]
    end

    subgraph LangGraph["LangGraph (Control Flow)"]
        E["retrieve_node"] --> F["synthesize_node"]
        F --> G["verify_node"]
    end

    B --> E
    D --> F
    C --> F
```

LangChain supplies splitter, embeddings, LLM client, and prompts. LangGraph calls them in order through its state machine.

### Stage 1 — Retrieve

```mermaid
flowchart TD
    Q["User Question"] --> EMB["Embed question\nBAI/bge-small-en-v1.5, 384 dim"]
    EMB --> LOAD["Load all chunks for repo"]
    LOAD --> COS["Compute cosine similarity"]
    COS --> BOOST["Apply scoring boosts\nREADME +0.65, manifests +0.25\nPenalize short chunks -0.40"]
    BOOST --> SORT["Sort by adjusted score"]
    SORT --> CL{"Query Intent Classifier"}
    CL -->|"Specific question"| TA["Track A: LOCAL\nHybrid 60% Vector + 40% BM25\nK = 5"]
    CL -->|"Collection question"| TB["Track B: GLOBAL\nSQL file-tree scan\n1 chunk per file, K = 12-16"]
    TA --> SYN["Pass to synthesize_node"]
    TB --> SYN
```

**Track A — Local (K = 5):**
- For specific questions ("How does verifySignature work?").
- Hybrid search: 60% vector similarity + 40% BM25 keyword matching.

**Track B — Global (K = 12–16):**
- For set-aggregation questions ("List all schemas").
- SQL `LIKE` scan on file paths. One definition chunk per matching file.
- Dynamic K expansion to 12–16.

### Stage 2 — Synthesize

```mermaid
flowchart TD
    CTX["Retrieved Context + Question"] --> SYS["Build system prompt\n13 ASD-STE100 rules"]
    SYS --> USR["Build user prompt\nContext + Question"]
    USR --> M1["Try Model 1: User configured"]
    M1 -->|"Fail"| M2["Try Model 2: Nemotron"]
    M2 -->|"Fail"| M3["Try Model 3: Ernie"]
    M3 -->|"Fail"| M4["Try Model 4: Particle"]
    M4 -->|"Fail"| FB["Hardcoded fallback answer"]
    M1 -->|"OK"| OUT["Raw markdown answer"]
    M2 -->|"OK"| OUT
    M3 -->|"OK"| OUT
    M4 -->|"OK"| OUT
```

- Temperature: 0.2. Max tokens: 1,600. Timeout: 12 s per model.
- If all 4 models fail, the system returns a basic answer from the first retrieved chunk.

### Stage 3 — Verify

```mermaid
flowchart TD
    ANS["Raw answer from synthesize"] --> PARSE["Parse citation patterns with regex"]
    PARSE --> CHECK["Check each path against files table"]
    CHECK --> SUFFIX["Try suffix matching if exact path missing"]
    SUFFIX --> CLAMP["Clamp line ranges to actual file length"]
    CLAMP --> MERGE["Merge overlapping ranges\nGap tolerance: 15 lines"]
    MERGE --> CAP["Cap at 5 unique citations"]
    CAP --> CLEAN["Output: clean answer + verified citations"]
```

- Every citation points to a real file with valid line numbers.
- If no citations survive, the top retrieved chunk is attached as fallback.

---

## Challenges Faced

### Challenge 1 — The Global Query Problem

**Problem:** A user asked "Tell me all schemas." The system returned only 2 chunks (README and one utility file). It missed 3 schema files.

```mermaid
flowchart TD
    UQ["Query: Tell me all schemas"] --> VS["Vector Similarity Search"]
    DB[("Database: 450 chunks")] --> VS
    VS --> HIT1["README.md\nScore: 0.88"]
    VS --> HIT2["webhookDispatcher.js\nScore: 0.74"]
    HIT1 --> CTX["Context: Only 2 chunks"]
    HIT2 --> CTX
    CTX --> LLM["LLM: Incomplete answer"]

    DB -.->|"Never retrieved"| MISS1["models/organization.js"]
    DB -.->|"Never retrieved"| MISS2["models/webhook.js"]
    DB -.->|"Never retrieved"| MISS3["models/user.js"]
```

**Root cause:**
- Vector search finds the nearest single chunk. It cannot gather distributed sets across files.
- `models/user.js` has field names but not the word "schema." README scored higher.
- Fixed K = 4 cannot hold 10 schemas from 10 files.

**Solution:** Dual-Track Retrieval Engine. Query classifier separates specific from collection questions. Track B uses SQL file-tree scan and expands K to 12–16. Priority protection in `ingest.py` prevents schema and route files from being dropped.

See [docs/12-challenges-global-query-dual-track.md](docs/12-challenges-global-query-dual-track.md) for full analysis.

### Challenge 2 — 512 MB RAM Limit on Render

**Problem:** ONNX Runtime + FastEmbed consumed more than 512 MB. The service crashed on boot.

**Solution:** Moved embeddings to OpenRouter cloud API (zero local RAM). Kept FastEmbed as local fallback.

### Challenge 3 — SSE Stream Disconnection

**Problem:** Render proxy killed idle TCP connections after 15 seconds. Stream terminated during LLM generation.

**Solution:** Heartbeat `: ping` events every 2.5 seconds. `X-Accel-Buffering: no` header to disable proxy buffering.

### Challenge 4 — UI Flickering

**Problem:** CSS Grid `transition-all` with shared `question` state caused full-page re-renders on typing.

**Solution:** Isolated `QuestionBar` into its own component. Switched layout to Flexbox with locked sidebar widths.

---

## Data Model

```mermaid
erDiagram
    repositories ||--o{ files : contains
    repositories ||--o{ chunks : contains
    files ||--o{ chunks : splits_into

    repositories {
        TEXT id PK
        TEXT owner
        TEXT name
        TEXT url
        TIMESTAMP created_at
    }
    files {
        TEXT id PK
        TEXT repo_id FK
        TEXT path
        INTEGER total_lines
        TEXT content
    }
    chunks {
        TEXT id PK
        TEXT repo_id FK
        TEXT file_id FK
        TEXT path
        INTEGER start_line
        INTEGER end_line
        TEXT content
        TEXT embedding
    }
```

- **repositories** — One row per indexed GitHub repo.
- **files** — Full file content for the viewer modal and citation verification.
- **chunks** — Language-aware code chunks with 384-dim embedding stored as JSON text.
- Max chunks per repo: 450. Chunk size: 900 characters. Overlap: 120 characters.

---

## Indexing Pipeline

```mermaid
flowchart TD
    URL["User pastes GitHub URL"] --> PARSE["Validate and parse owner/name"]
    PARSE --> CLONE["Shallow clone depth=1"]
    CLONE --> WALK["Walk file tree\nSkip: node_modules, .git, binaries, images"]
    WALK --> STORE["Store each file in files table"]
    STORE --> CHUNK["Language-aware chunking\n900 chars, 120 overlap"]
    CHUNK --> PRIORITY["Priority balancing\nKeep README, entry points, models, routes"]
    PRIORITY --> EMBED["Generate embeddings\n384-dim vectors"]
    EMBED --> INSERT["Batch INSERT into chunks table\n50 per batch"]
    INSERT --> CLEANUP["Delete clone directory"]
    CLEANUP --> DONE["Return repo_id, files_indexed, chunks_indexed"]
```

---

## SSE Event Protocol

```mermaid
sequenceDiagram
    participant Client as Browser
    participant Server as FastAPI

    Client->>Server: POST /repos/{id}/ask
    Server-->>Client: event: status (step 1 - Searched repo)
    Server-->>Client: event: status (step 2 - Followed connections)
    Server-->>Client: event: status (step 3 - Verifying answer)
    loop Token stream
        Server-->>Client: event: token (word by word)
    end
    Server-->>Client: event: citation (path, start, end)
    Server-->>Client: event: done (conversation_id, verified count)
```

---

## Tech Stack

| Layer | Technology |
|-------|------------|
| Frontend | React 18, React Router v7, Tailwind CSS 3, Mermaid 12, react-markdown, DOMPurify |
| Backend | FastAPI, Python 3.11+, LangGraph, LangChain, HTTPX |
| Embeddings | OpenRouter Cloud (primary), FastEmbed BAAI/bge-small-en-v1.5 (fallback) |
| Search | Cosine similarity + BM25 hybrid, brute-force over 450 chunks |
| Database | SQLite (local), Turso Cloud LibSQL (production) |
| LLM Gateway | OpenRouter — free-tier models with 4-model fallback |
| Git | GitPython — shallow clone depth=1 |
| Packages | uv (backend), pnpm (frontend) |
| Build | Vite 5 |
| Deployment | Render (backend), Vercel (frontend), GitHub Actions keep-alive |

---

## Project Structure

```mermaid
flowchart TD
    Root["RepoAsk/"] --> BE["backend/"]
    Root --> FE["frontend/"]
    Root --> DOCS["docs/ (13 files)"]

    BE --> APP["app/"]
    APP --> MAIN["main.py — Routes, SSE"]
    APP --> ING["ingest.py — Clone, Chunk, Embed"]
    APP --> ASK["ask.py — Search, Verify"]
    APP --> GR["graph.py — LangGraph Workflow"]
    APP --> DBF["db.py — SQLite / Turso"]

    FE --> SRC["src/"]
    SRC --> VIEWS["views/"]
    VIEWS --> HV["HomeView.jsx — Paste URL, Progress"]
    VIEWS --> AV["AnswerView.jsx — Workspace, Answer"]
    SRC --> COMP["components/"]
    COMP --> MR["MarkdownRenderer.jsx"]
    COMP --> MV["MermaidViewer.jsx"]
    COMP --> FVM["FileViewerModal.jsx"]
    SRC --> API["api/client.js — SSE Client"]
```

---

## Quick Start

**Prerequisites:** Python 3.11+, Node.js 18+, pnpm, Git.

### Backend

```bash
cd backend
python -m venv .venv

# Windows:
.venv\Scripts\activate
# macOS / Linux:
source .venv/bin/activate

pip install -r requirements.txt
cp .env.example .env
# Add your OpenRouter API key (free at https://openrouter.ai/keys)

uvicorn app.main:app --reload --port 8000
```

### Frontend

```bash
cd frontend
pnpm install
pnpm dev
```

Open `http://localhost:5173`. Paste a GitHub URL. Ask a question.

> **Do not commit the `.env` file.** It contains secret API keys.

---

## Deployment

```mermaid
flowchart LR
    User["User"] --> Vercel["Vercel\nFrontend SPA\nFree"]
    Vercel --> Render["Render\nFastAPI Backend\nFree"]
    Render --> Turso["Turso Cloud\nLibSQL Database\nFree 9 GB"]
    Render --> OR["OpenRouter\nLLM + Embeddings\nFree tier"]
    GH["GitHub Actions\nKeep-alive cron\nEvery 14 min"] --> Render
```

See [docs/11-deployment-guide.md](docs/11-deployment-guide.md) for step-by-step instructions.

---

## Roadmap

### Completed
- Repository cloning and indexing pipeline.
- Language-aware AST chunking (18+ languages).
- LangGraph RAG pipeline (retrieve, synthesize, verify).
- Citation verification gate.
- SSE streaming with live status updates.
- Mermaid diagram rendering in answers.
- File viewer modal with line highlighting.
- Multi-model LLM fallback chain.
- Dual-Track retrieval engine (Local + Global).
- ASD-STE100 writing constraints.

### Planned
- **HyDE** — Turn question into a synthetic document before retrieval.
- **Tree-Sitter chunking** — Symbol-level code splitting.
- **Corrective RAG (CRAG)** — Self-reflection loop to repair inaccurate answers.
- **In-app code viewer** — Split-screen: answer and code side by side.
- **Call graph** — Store import relationships in Turso for impact analysis.
- **Conversation memory** — Use previous Q&A as context for follow-up questions.
- **Private repo support** — Accept GitHub PAT for authenticated cloning.

See [docs/10-roadmap.md](docs/10-roadmap.md) for the full list.

---

## Documentation

| # | Document | Topic |
|---|----------|-------|
| 1 | [Idea & Solution](docs/01-idea-and-solution.md) | Problem, solution, target users |
| 2 | [Architecture](docs/02-architecture.md) | System diagram, data flows, SSE protocol |
| 3 | [User Flow](docs/03-user-flow.md) | Screen-by-screen walkthrough |
| 4 | [Decisions & Tech Stack](docs/04-architectural-decisions-and-tech-stack.md) | 7 ADRs with rationale |
| 5 | [AI Pipeline](docs/05-ai-model-pipeline.md) | RAG details, embeddings, scoring |
| 6 | [Data Model](docs/06-data-model.md) | Schema, entity relationships, limits |
| 7 | [API Reference](docs/07-api-reference.md) | Endpoints with request/response examples |
| 8 | [Setup](docs/08-deployment-and-setup.md) | Local dev, project structure, env variables |
| 9 | [Security & Limits](docs/09-security-and-limitations.md) | Security model, known limitations |
| 10 | [Roadmap](docs/10-roadmap.md) | Completed and planned features |
| 11 | [Deployment Guide](docs/11-deployment-guide.md) | Free zero cold-start deployment |
| 12 | [Global Query Challenge](docs/12-challenges-global-query-dual-track.md) | Root cause and Dual-Track solution |
| U1 | [Upgrade 01](docs/Upgrade_01.md) | 9-phase LangChain and LangGraph plan |

---

## License

This project is for educational and portfolio purposes.
