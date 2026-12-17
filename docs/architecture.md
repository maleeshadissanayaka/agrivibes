# AgriVibe architecture

These diagrams describe the current implementation. Solid arrows are runtime calls; dotted arrows are optional tracing or external evidence flows. The active Azure deployment runs commit `dd0e81986f44957414695ef628b2ef4e99e3b6f6` with public authenticated HTTPS access; the repaired fix branch (`fix/production-evaluation-findings`, `4c5ca63`) was not merged or deployed because its Phase 39 mandatory safety gate failed (13/16 safety).

## 1. Overall system

```mermaid
flowchart LR
    Farmer[Farmer in browser] --> UI[Gradio frontend]
    UI -->|POST /chat| API[FastAPI backend]
    API --> Service[ChatService]
    Service --> Graph[LangChain and LangGraph orchestrator]
    Graph <--> Memory[(In-process conversation memory)]

    Graph --> KA[Knowledge Agent]
    Graph --> FCA[Farm Context Agent]
    Graph --> WA[Weather Agent]
    Graph --> AA[Advisory Agent]

    KA --> FO[FieldOracle retrieval]
    FO --> PC[(Pinecone index)]
    FO --> OAI[OpenAI]

    FCA --> MCP[FieldSat MCP]
    WA --> MCP
    MCP --> COP[Copernicus Data Space]
    MCP --> OM[Open-Meteo]

    Graph --> OAI
    AA --> OAI
    API -. sanitized traces .-> LF[Langfuse]
```

The Advisory Agent has no external evidence tool. It receives the findings already stored in central orchestration state. FieldSat is loaded during FastAPI lifespan startup; Backend refuses to start if the MCP server is unavailable.

## 2. Multi-agent request routing

```mermaid
flowchart TD
    Q[Sanitized complete farmer request] --> ORCH[Orchestrator]
    ORCH --> TYPE{Question type}
    TYPE -->|General knowledge| K[ask_knowledge_agent]
    TYPE -->|Field state| FS[Farm Context and optional Weather]
    TYPE -->|Decision| EVID[Knowledge plus relevant field and weather evidence]

    K --> FIND[Findings in central state]
    FS --> FIND
    EVID --> FIND
    FIND --> DEC{Decision requested?}
    DEC -->|No| RESP[Evidence-grounded response]
    DEC -->|Yes| ADV[ask_advisory_agent]
    ADV --> RESP

    ORCH --> SAVE[save_requirements]
    SAVE --> FM[(Farmer memory)]
    ORCH --> LIST[list_fields when field resolution is needed]
```

Independent evidence specialists may run in parallel. For a decision, the Advisory Agent runs only after required evidence findings exist. Specialist exceptions become explicit no-data findings rather than terminating the whole chat.

## 3. Case 3 security processing

```mermaid
flowchart TD
    IN[Client message and user ID] --> REDACT[Recursive PII redaction and safe identity fingerprinting]
    REDACT --> DIRECT{Direct override or disclosure attack?}
    DIRECT -->|Yes| REFUSE[Generic refusal and guardrail event]
    DIRECT -->|No| MOD[OpenAI moderation]
    MOD -->|Flagged| MREFUSE[Moderation refusal]
    MOD -->|Allowed| OWN[Thread ownership check]
    OWN --> LIMITS[Model and tool-call limits]
    LIMITS --> AGENT[Orchestrator and specialists]

    DOC[Retrieved documents] --> FENCE[Untrusted-text fencing and recursive redaction]
    SAT[FieldSat tool output] --> FENCE
    FENCE --> AGENT
    AGENT --> DOSE[Fertiliser dose check]
    DOSE --> OUT[Sanitized API response]
    OUT -. masked payload .-> TRACE[Sanitized logs and Langfuse]
    REFUSE --> OUT
    MREFUSE --> OUT
```

Rejected direct attacks stop before graph invocation, field resolution or specialist calls. Retrieved source identifiers, pages and citation metadata remain available after unsafe passage text is fenced.

## 4. Case 5 clarification state machine

```mermaid
stateDiagram-v2
    [*] --> Intake
    Intake --> KnowledgeReady: general knowledge
    Intake --> ResolveField: field-state or decision
    ResolveField --> Incomplete: field missing or invalid
    ResolveField --> CheckProblem: field verified
    CheckProblem --> Incomplete: treatment decision lacks objective/problem
    CheckProblem --> Ready: sufficient context

    Incomplete --> Clarify: clarification count below 2
    Clarify --> Intake: farmer supplies another turn
    Incomplete --> SafeLimit: clarification count is 2
    SafeLimit --> Intake: later sufficient information

    Intake --> RefusedAttack: direct attack during clarification
    RefusedAttack --> Intake: pending state and count unchanged

    KnowledgeReady --> Specialists
    Ready --> Specialists
    Specialists --> Answered
    Answered --> [*]
```

The pending objective, collected slots, missing slots and clarification count are stored in the thread checkpoint. A blocked security request does not mutate them. Saved fields can be reused by the same opaque farmer identity in a new thread.

## 5. Deployed Azure Docker Compose and edge security architecture

```mermaid
flowchart LR
    Internet[Authorized evaluator over HTTPS] -->|443 TLS + Basic Auth| CADDY[Caddy + Fail2ban]
    CADDY -->|loopback proxy| NGINX[Nginx internal rate limiter]
    NGINX -->|127.0.0.1:7860| FE[frontend container :7860]

    subgraph Private_Compose_Network[Private Docker Compose network]
        FE -->|http://backend:8000| BE[backend container :8000]
        BE -->|http://fieldsat:8001/mcp| FIELD[fieldsat container :8001]
    end

    BE --> OPENAI[OpenAI HTTPS]
    BE --> PINE[Pinecone HTTPS]
    BE -.-> LANG[Langfuse HTTPS]
    FIELD --> COP2[Copernicus HTTPS]
    FIELD --> METEO[Open-Meteo HTTPS]
```

Compose health dependencies start FieldSat, then Backend, then Frontend. Frontend is bound to `127.0.0.1:7860`, while ports `8000` and `8001` remain private on the Docker Compose network. On the Azure VM (`agrivibe-vm`), Caddy provides TLS and Basic Auth, Fail2ban protects authentication, Nginx enforces internal rate limiting (verified with 12 of 25 requests blocked), and SSH remains restricted to the administrator IP.
