# ScheduleFlow: Complete Multimodal Enterprise System Architecture

![ScheduleFlow Final Unified Architecture Diagram](final_unified_architecture.jpg)

## 1. Executive Summary & Problem Scope
ScheduleFlow is an enterprise-grade multimodal scheduling ecosystem that bridges human natural language (text & real-time voice) with deterministic constraint optimization (**Google OR-Tools CP-SAT**). The system enforces a strict 3-tier Role-Based Access Control (RBAC) architecture separating **Operations Admin**, **3 Dedicated Department Managers**, and **Field Workers**, supported by an **LLM Thinking & Adversarial Shield**, a **Dataset-Agnostic USIR Ingestion Engine**, and an **Automated Outbound Dispatch Loop**.

---

## 2. Complete 5-Tier System Architecture Diagram

```mermaid
flowchart TD
    %% Tier 1
    subgraph T1 ["TIER 1: 3-TIER RBAC & MULTIMODAL INGRESS LAYER"]
        direction TB
        Admin_UI["👑 Admin Portal<br/>(Cross-Team Oversight, Manager Leave Desk)"]
        subgraph Managers ["👔 Unified Manager Portal (Username & Password Auth)"]
            MgrLogin["🔐 Login Gate<br/>sarah.alpha -> Team Alpha (Cloud)<br/>david.beta -> Team Beta (Edge)<br/>elena.gamma -> Team Gamma (Hybrid)"]
        end
        Worker_UI["👷 Worker Portal<br/>(Availability Calendar, Leave Forms, Shift Timetable)"]
        Voice_Ingress["🎤 Voice Subsystem<br/>(WebRTC, Silero VAD, Streaming STT/TTS)"]
    end

    %% Tier 2
    subgraph T2 ["TIER 2: TRANSLATION, LLM THINKING & ORCHESTRATION LAYER"]
        StateMgr["Conversational State Manager<br/>& Ambiguity Threshold Resolver"]
        LLM_Shield["LLM Thinking Engine & Adversarial Shield<br/>• Internal CoT Deliberation Budget<br/>• Entity Grounding (Rejects Unknown Roster Entities)<br/>• Physical & Temporal Sanity (24h/day cap)<br/>• Anti-Confusion & Trick Injection Blocker"]
        PydanticGuard["Pydantic Schema Validator<br/>(Zero-Hallucination AST Model)"]
        ToolDispatcher["Function / Tool Dispatcher<br/>(submit_constraints, relax_constraint)"]
    end

    %% Tier 3
    subgraph T3 ["TIER 3: DETERMINISTIC OPTIMIZATION CORE"]
        Compiler["Constraint Compiler (AST / IR)"]
        CPSAT["Google OR-Tools CP-SAT Solver<br/>(Hard Constraints Zero-Violation Proof<br/>+ Soft Objective Optimization)"]
        MUC["Infeasibility & MUC Conflict Analyzer<br/>(Minimal Unsatisfiable Core Diagnostics)"]
    end

    %% Tier 4
    subgraph T4 ["TIER 4: DATASET-AGNOSTIC USIR & PERSISTENCE LAYER"]
        USIR["Universal Schema Profiler (USIR Adapter)<br/>• Activities (Tasks/Shifts, DAG Precedence, Durations)<br/>• Resources (Workers/Nodes/Machines, Capacity, Caps)<br/>• Constraints (Disjunctive Non-Overlap, Cumulative Bounds)"]
        Storage["Persistence & Audit Store<br/>• Dynamic Workflow Benchmark Dataset (2000+ Tasks)<br/>• Synthetic Enterprise Roster (3 Teams, 15 Total Staff)<br/>• PostgreSQL / SQLite (Runs, Proofs, Snapshots)"]
    end

    %% Tier 5
    subgraph T5 ["TIER 5: WORKER OUTBOUND DISPATCH & CLOSED-LOOP NOTIFICATIONS"]
        Dispatcher["Notification & Dispatch Orchestrator"]
        Channels["Outbound Channels (SMS / WhatsApp / Automated Call IVR)"]
        ResponseLoop["Response Listener & Auto Re-Solve Engine<br/>• Accepted -> Marked [CONFIRMED]<br/>• Declined -> Marks Worker Unavailable & Triggers Re-Solve"]
    end

    %% Inter-Tier Connections
    T1 -->|"Text Prompts & Voice Transcripts"| StateMgr
    StateMgr --> LLM_Shield
    LLM_Shield --> PydanticGuard
    PydanticGuard --> ToolDispatcher
    ToolDispatcher --> Compiler

    USIR --> Compiler
    Compiler --> CPSAT

    CPSAT -->|"Status: OPTIMAL / FEASIBLE"| T1
    CPSAT -->|"Status: INFEASIBLE (Root-Cause Explanation)"| T1
    CPSAT -->|"Publish Solved Schedule Event"| Dispatcher

    CPSAT --> Storage
    MUC --> T1

    Dispatcher --> Channels
    Channels --> ResponseLoop
    ResponseLoop -->|"Worker Declined? Trigger CP-SAT Re-Solve"| CPSAT
```

---

## 2. Universal Scheduling Intermediate Representation (USIR)

To support **any** scheduling or workflow dataset (computational task DAGs, hospital nurse rosters, manufacturing job-shops, airline crews), the system abstracts all domain data into three universal primitives:

```mermaid
classDiagram
    class USIR_Model {
        +List~Activity~ activities
        +List~Resource~ resources
        +List~ConstraintRule~ constraints
        +ObjectiveConfig objective
    }

    class Activity {
        +str id
        +int duration
        +int priority
        +List~str~ predecessors
        +Dict~str, float~ resource_demands
        +TimeWindow time_window
    }

    class Resource {
        +str id
        +float capacity
        +float speed_or_skill
        +Dict~str, Any~ attributes
        +List~TimeWindow~ availability
        +float max_cumulative_load
    }

    class ConstraintRule {
        +str rule_id
        +LiteralType type
        +bool is_hard
        +Dict~str, Any~ parameters
    }

    USIR_Model *-- Activity
    USIR_Model *-- Resource
    USIR_Model *-- ConstraintRule
```

### Universal Schema Adaptation Matrix

| Domain Dataset | Universal `Activity` | Universal `Resource` | Universal `Precedence / DAG` | Universal `Capacity / Demand` |
| :--- | :--- | :--- | :--- | :--- |
| **Compute DAGs (`Dynamic_Workflow.csv`)** | `Task_Record_ID` (MI Length) | `Assigned_Node` (MIPS, Environment) | `Task_Dependency_Level` | `CPU_Utilization`, `Memory_Usage` |
| **Healthcare / Nurse Staffing** | Shift (Date, Shift Window) | Nurse (Seniority, Certifications) | Consecutive Shift Rest Rules | Required Nurse-to-Patient Ratio |
| **Job-Shop Manufacturing** | Operation / Batch Run | Machine / Assembly Station | Process sequence $Op_1 \rightarrow Op_2$ | Power draw, Tool slots |
| **Logistics & Delivery Fleet** | Delivery Order / Route Stop | Vehicle / Driver | Delivery time windows & route order | Payload weight, Driver drive-time cap |

---

## 2. Unified Multimodal System Architecture Diagram

```mermaid
flowchart TD
    subgraph Ingress ["Layer 1: Multimodal Ingress & Presentation Layer"]
        subgraph Web_UI ["Text & Visual UI"]
            ChatInput["Text Prompt Input"]
            ScheduleGrid["Interactive Schedule Grid / Gantt"]
            DiffViewer["Schedule Diff & Conflict Inspector"]
        end
        subgraph Voice_Pipeline ["Voice Agent Pipeline"]
            Mic["Manager Microphone"] -->|"Opus Stream"| VAD["Voice Activity Detection (Silero VAD)"]
            VAD --> STT["Real-Time STT (Whisper / Gemini Live)"]
            TTS["Streaming TTS (ElevenLabs / Google Cloud)"] --> Speaker["Audio Feedback / Voice Response"]
        end
    end

    subgraph Orchestration ["Layer 2: Dialogue & Constraint Orchestration Layer"]
        ConvManager["Conversational State Manager & Ambiguity Resolver"]
        LLM["LLM Structured Extraction Engine"]
        Validator["Pydantic Schema & Guardrail Validator"]
        ToolDispatcher["Function / Tool Dispatcher (submit_constraints, relax_constraint)"]
    end

    subgraph Optimization ["Layer 3: Deterministic Optimization Core"]
        Compiler["Constraint Compiler (AST / IR)"]
        CPSATSolver["Google OR-Tools CP-SAT Solver"]
        ConflictAnalyzer["Infeasibility & MUC Conflict Explainer"]
    end

    subgraph Persistence ["Layer 4: Data & Persistence Layer"]
        DatasetStore[("Dynamic Workflow Scheduling Dataset<br/>& Employee Roster Profiles")]
        WriteBuffer["Write-Behind Coalescing Buffer<br/>• Merges duplicate row edits<br/>• 2.5s Batch Flush + Backoff (429)<br/>• Atomic increment_metric() RPC"]
        DB[("Supabase (Free Cloud PostgreSQL)<br/>Live Tables + system_metrics + Audit")]
    end

    subgraph Dispatch ["Layer 5: Worker Outbound Dispatch & Notification Engine"]
        NotificationMgr["Notification & Dispatch Orchestrator"]
        SMS_Gateway["SMS & Messaging Gateway (Twilio / WhatsApp API / FCM)"]
        Voice_Dialer["Outbound Voice Call Dialer (Twilio Voice / WebRTC IVR)"]
        WorkerConfirm["Worker Response / Shift Confirmation Listener"]
    end

    ChatInput --> ConvManager
    STT --> ConvManager
    ConvManager -->|"Ambiguity detected? Clarify via voice/chat"| TTS
    ConvManager -->|"Prompt + Active Context"| LLM
    LLM --> Validator
    Validator --> ToolDispatcher
    ToolDispatcher -->|"Validated Constraint Model"| Compiler

    DatasetStore --> Compiler
    Compiler --> CPSATSolver

    CPSATSolver -->|"Status: OPTIMAL / FEASIBLE"| ScheduleGrid
    CPSATSolver -->|"Status: OPTIMAL (Audio Summary)"| TTS
    CPSATSolver -->|"Publish Schedule Event"| NotificationMgr
    NotificationMgr -->|"Send Shift Alerts"| SMS_Gateway
    NotificationMgr -->|"Automated Shift Phone Calls"| Voice_Dialer
    SMS_Gateway --> Worker["Field Workers / Employees"]
    Voice_Dialer --> Worker
    Worker -->|"Confirm / Decline Shift (SMS/Voice/DTMF)"| WorkerConfirm
    WorkerConfirm -->|"Worker Declined? Trigger Re-Solve"| ToolDispatcher

    CPSATSolver -->|"Status: INFEASIBLE"| ConflictAnalyzer
    ConflictAnalyzer -->|"Visual Conflict Breakdown"| DiffViewer
    ConflictAnalyzer -->|"Verbal Conflict Explanation & Relaxation Advice"| TTS

    ScheduleGrid -->|"Manual Override / Re-solve"| ToolDispatcher
    CPSATSolver --> WriteBuffer
    WriteBuffer -->|"Batch Upsert + Atomic RPC"| DB
```

---

## 3. Dataset Mapping (`Dynamic_Workflow_Scheduling_Dataset.csv`)

The system maps dataset schema attributes to workforce and computational scheduling primitives:

| Dataset Field | Workforce Scheduling Equivalent | Mathematical Solver Role |
| :--- | :--- | :--- |
| `Task_Record_ID` | Work Shift / Job Unit | Task index $j \in J$ |
| `Task_Length_MI` | Shift Duration / Workload Volume | Task duration $D_j$ |
| `Task_Priority` | Shift Criticality (Level 1–5) | Objective weight $W_j$ for soft constraint optimization |
| `Task_Dependency_Level` | Operational Precedence Requirement | Precedence rule: $S_b \ge S_a + D_a$ |
| `Task_Arrival_Time` | Shift Earliest Start Window | Domain lower bound: $S_j \ge \text{Arrival}_j$ |
| `CPU_Utilization` / `Memory_Usage` | Physical / Mental Effort Load | Resource consumption vectors $\vec{R}_j$ |
| `Node_Trust_Score` | Worker Reliability / Certification Level | Boolean assignment guard: $\text{Trust}_w \ge \text{MinTrust}_j$ |
| `Node_Processing_Speed_MIPS` | Skill Tier / Seniority | Eligibility mask: Worker skill matches task complexity |
| `System_Load_Level` | Overtime & Fatigue Saturation | Worker maximum weekly cumulative limit |
| `Execution_Environment` | Facility / Department (Cloud/Edge/Hybrid) | Resource allocation domain partition |
| `Assigned_Node` | Assigned Employee / Worker Unit | Binary decision variable: $X_{w, j} \in \{0, 1\}$ |

---

## 4. Layer Architecture & Modules

### 4.1. Natural Language Translation Layer
* **Role**: Parses user prompts into strict, typed constraint objects.
* **Non-functional Guarantee**: LLM **never** invents schedule allocations; it only outputs formal AST/JSON representations.
* **Schema Definition**:
  * **Entity**: Worker ID, Shift ID, Department/Node.
  * **Constraint Type**: Hard (must satisfy) vs Soft (preferential).
  * **Operator**: `<=`, `>=`, `==`, `forbidden_overlap`, `precedence`, `required_qualification`.
* **Guardrails**: Pydantic schema validation rejects malformed tokens, requesting user rephrase.

### 4.2. Constraint Compiler & Modeling Layer
* **Role**: Translates validated JSON constraints into mathematical constraints for Google OR-Tools CP-SAT.
* **Formulation**:
  * **Decision Variables**:
    * $X_{w, s, d} \in \{0, 1\}$ (Worker $w$ assigned to Shift $s$ on Day $d$).
  * **Hard Constraints**:
    * Shift Coverage: $\sum_{w} X_{w, s, d} \ge \text{RequiredHeadcount}_{s, d}$
    * Maximum Consecutive Workdays: $\sum_{k=0}^{6} \text{WorkedDay}_{w, d+k} \le 5$
    * Daily Shift Exclusivity: $\sum_{s} X_{w, s, d} \le 1$
    * Qualification Matching: $X_{w, s, d} = 0 \quad \forall w \text{ where } \text{Skill}_w < \text{ReqSkill}_s$
  * **Soft Objective Optimization**:
    $$\min \left( \alpha \sum | \text{Hours}_w - \bar{H} | + \beta \sum \text{UnmetPreferences}_w - \gamma \sum \text{AssignedPriorityTasks} \right)$$

### 4.3. Infeasibility Analysis & Conflict Resolution Layer
* **Problem**: Infeasible constraints must not produce hallucinations.
* **Solution**: Minimal Unsatisfiable Core (MUC) Extraction:
  * Solver tags every constraint with a named Boolean enforcement literal ($b_i$).
  * Upon `INFEASIBLE`, solver computes minimal subset of literals that cause contradiction.
  * Translates conflicting constraint IDs back to natural language statements for user review.

### 4.4. UI & Schedule Comparison View
* **3-Tier Role-Based Portal**:
  1. **Admin Portal**: Multi-team oversight (Team Alpha, Beta, Gamma), manager/worker performance tracker, and manager leave approval desk (Sick, Paid, Unpaid) with automated SMS dispatch.
  2. **Manager Portal**: 3 dedicated department managers with team visibility, worker leave approval queue (Accept/Decline), manager's own availability/leave requests to Admin, and natural-language CP-SAT shift solver.
  3. **Worker Portal**: Availability calendar, leave submission (Sick, Paid, Unpaid), assigned shift timetable, and SMS notification stream.
* **Interactive Grid & Differential View**: Renders assignments across time slots, highlighting constraint satisfaction and metric changes.

### 4.5. Worker Outbound Dispatch & Notification Engine (SMS & Call)
* **Goal**: Dispatches shift allocations to workers and collects acknowledgments.
* **Channels**:
  * **Messaging**: Automated SMS / WhatsApp via Twilio / AWS SNS / Firebase Cloud Messaging (FCM).
  * **Automated Call**: Outbound automated voice agent via Twilio Voice / ElevenLabs Conversational AI. Calls worker phone, reads shift details, captures confirmation via speech or keypad (DTMF: "Press 1 to accept, 2 to decline").
* **Closed-Loop Rescheduling**:
  * If worker declines or fails to confirm within a timeout window, system marks worker unavailable for that slot and automatically triggers an incremental re-solve in OR-Tools CP-SAT to reassign replacement.

---

## 5. Technology Stack

* **Client**: React / Next.js, TailwindCSS, FullCalendar / D3.js timeline
* **API Service**: FastAPI (Python 3.11+)
* **Constraint Solver**: Google OR-Tools CP-SAT (`ortools.sat.python.cp_model`)
* **LLM Engine**: LLM (Google Gemini / OpenAI / Anthropic) via Instructor / Pydantic schema enforcement
* **Database**: PostgreSQL / SQLite (via SQLAlchemy)
