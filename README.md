# ScheduleFlow: Natural-Language & Voice Workforce Scheduling System

ScheduleFlow is an intelligent workforce and task scheduling system that translates natural-language operational requirements (via text chat or voice) into formal mathematical constraints, executes a deterministic constraint solver (**Google OR-Tools CP-SAT**), and presents optimal, violation-free timetables on an interactive visual grid.

When conflicting constraints make a schedule mathematically impossible, ScheduleFlow computes a **Minimal Unsatisfiable Core (MUC)** and clearly explains the conflict to the user instead of hallucinating an infeasible schedule.

---

## 1. System Architecture Diagram

```mermaid
flowchart TD
    %% Multimodal Input
    subgraph Client ["1. Multimodal Presentation Layer"]
        direction TB
        UI_Chat["Text Chat Input"]
        UI_Grid["Interactive Schedule Grid / Gantt"]
        UI_Diff["Schedule Diff & Conflict Inspector"]
        Voice_In["Microphone (WebRTC + Silero VAD)"]
        Voice_Out["Streaming Audio Response (TTS)"]
    end

    %% Voice & Language Ingestion
    subgraph Ingestion ["2. Ingestion & Dialogue Layer"]
        STT["Real-Time STT (Whisper / Gemini Live)"]
        DialogMgr["Conversational State & Ambiguity Resolver"]
        LLM["LLM Structured Extractor"]
        Pydantic["Pydantic Schema & Guardrails"]
    end

    %% Core Optimization
    subgraph Core ["3. Optimization & Solver Core"]
        Compiler["Constraint Compiler (AST Engine)"]
        ORTools["Google OR-Tools CP-SAT Solver"]
        ConflictEngine["Infeasibility & MUC Analyzer"]
    end

    %% Data & State
    subgraph Data ["4. Data & Persistence Layer"]
        Dataset[("Dynamic Workflow & Roster Data<br/>(Employees, Shifts, Nodes)")]
        DB[("PostgreSQL / SQLite Storage<br/>(Runs, Schedules, Snapshots)")]
    end

    %% Outbound Worker Dispatch
    subgraph WorkerDispatch ["5. Worker Outbound Dispatch & Notification"]
        DispatchMgr["Notification Dispatcher"]
        SMS["SMS & WhatsApp Gateway (Twilio / FCM)"]
        VoiceCall["Outbound Automated Dialer (Twilio Voice / IVR)"]
        WorkerPhone["Worker Phone (SMS / Voice Call)"]
    end

    %% Flow connections
    UI_Chat --> DialogMgr
    Voice_In --> STT --> DialogMgr

    DialogMgr -->|"Ambiguity? Clarify"| Voice_Out
    DialogMgr -->|"Ambiguity? Clarify"| UI_Chat

    DialogMgr --> LLM
    LLM --> Pydantic
    Pydantic -->|"Validated Constraint Model"| Compiler

    Dataset --> Compiler
    Compiler -->|"Variables & Equations"| ORTools

    ORTools -->|"Status: OPTIMAL / FEASIBLE"| UI_Grid
    ORTools -->|"Audio Summary"| Voice_Out
    ORTools -->|"Trigger Worker Alerts"| DispatchMgr
    DispatchMgr -->|"Send Shift Message"| SMS
    DispatchMgr -->|"Automated Phone Call"| VoiceCall
    SMS --> WorkerPhone
    VoiceCall --> WorkerPhone
    WorkerPhone -->|"Confirm / Decline (DTMF or Voice)"| DispatchMgr
    DispatchMgr -->|"Worker Declined? Trigger Re-Solve"| Compiler

    ORTools -->|"Status: INFEASIBLE"| ConflictEngine

    ConflictEngine -->|"Visual Conflict Breakdown"| UI_Diff
    ConflictEngine -->|"Verbal Conflict Explanation"| Voice_Out

    UI_Grid -->|"Manual Tweak / Re-solve"| Compiler
    ORTools --> DB
```

---

## 2. Step-by-Step Execution Flow (Sequence Diagram)

```mermaid
sequenceDiagram
    autonumber
    actor User as Manager (Text/Voice)
    participant UI as ScheduleFlow Client
    participant Agent as Dialogue & LLM Engine
    participant Guard as Pydantic Schema
    participant Solver as OR-Tools CP-SAT
    participant MUC as Conflict Analyzer
    participant DB as Persistence DB

    User->>UI: "We need 2 senior workers on Friday night, cap John at 30h"
    UI->>Agent: Stream audio / prompt text
    Agent->>Agent: Resolve entities against employee roster
    alt Missing information / Ambiguity
        Agent-->>User: "Which Friday date do you mean: Nov 28 or Dec 5?"
        User->>Agent: "Nov 28"
    end
    Agent->>Guard: Extract constraint JSON schema
    Guard-->>Agent: Validated Pydantic Constraint Model
    Agent->>Solver: Compile AST and load CP-SAT Model

    alt Model is Feasible
        Solver->>Solver: Optimize (Fairness, Preferences, Coverage)
        Solver->>DB: Save generated schedule
        Solver->>UI: Render assignments in Interactive Grid
        Solver->>User: Spoken confirmation: "Roster generated with 0 violations."
        rect rgb(20, 35, 50)
            note right of Solver: Automated Outbound Notification to Worker
            Solver->>Worker: SMS: "You are assigned to Friday Night Shift (8PM-4AM). Reply YES to confirm."
            Solver->>Worker: Automated Call: "Hello Alice, new shift assigned. Press 1 to accept, 2 to decline."
            alt Worker Accepts
                Worker-->>Solver: "1" (Confirmed)
                Solver->>UI: Update status badge: Alice [CONFIRMED]
            else Worker Declines / Unreachable
                Worker-->>Solver: "2" (Declined)
                Solver->>UI: Alert: Alice declined Friday night.
                Solver->>Solver: Mark Alice unavailable for slot & re-solve replacement
            end
        end
    else Model is Infeasible
        Solver->>MUC: Identify minimal conflict subset
        MUC->>Agent: "Rule 1 (2 seniors on Fri night) conflicts with Rule 2 (John cap 30h)"
        Agent->>UI: Highlight red conflict rows in Diff Inspector
        Agent->>User: Spoken warning: "Cannot satisfy both rules. Relax John's cap or allow junior?"
    end
```

---

## 3. How Core Components Work

### 3.1. Strict Separation: LLM vs. Solver
* **LLM Role**: Semantic parser only. It maps unstructured language into strict, typed JSON constraint definitions (`ShiftConstraint`, `WorkerLimit`, `PrecedenceRule`).
* **CP-SAT Solver Role**: Mathematical engine. All decision variables ($X_{w, s, d} \in \{0, 1\}$) and hard/soft bounds are compiled outside the LLM. Zero violations guaranteed on hard constraints.

### 3.2. Universal Dataset Adapter (Flexible for ANY Scheduling Dataset)
ScheduleFlow is **dataset-agnostic**. Rather than hardcoding column names, an automated Schema Profiler maps arbitrary CSV, JSON, or SQL datasets into a **Universal Scheduling Intermediate Representation (USIR)**:

* **Universal Primitive 1: `Activity` (What needs to be scheduled)**
  * Represents shifts, compute tasks, machine operations, deliveries.
  * Fields: `id`, `duration`, `priority`, `earliest_start`, `deadline`, `required_skills/specs`, `predecessors`.
* **Universal Primitive 2: `Resource` (Who/What executes it)**
  * Represents employees, compute nodes, machinery, vehicles.
  * Fields: `id`, `capacity`, `speed/skill_tier`, `availability_windows`, `max_load/hours_cap`.
* **Universal Primitive 3: `ConstraintSet` (Rules & Boundaries)**
  * Hard: No-overlap, cumulative capacity limits, precedence ($A \rightarrow B$), qualification match.
  * Soft: Workload fairness, preferences, cost/energy minimization.

#### Cross-Domain Dataset Support
| Domain | `Activity` Primitive | `Resource` Primitive | Hard Constraints | Objective |
| :--- | :--- | :--- | :--- | :--- |
| **Compute Workflow (`Dynamic_Workflow.csv`)** | Task ID (`Task_Length_MI`) | Node (`Cloud/Edge/Hybrid`, MIPS) | RAM/CPU bounds, DAG dependencies | Minimize Makespan & Latency |
| **Workforce / Shift Roster** | Shift (Morning, Night, 8h) | Employee (Nurse, Guard, Cashier) | Max weekly hours, mandatory rest | Maximize Fairness & Preference |
| **Manufacturing Job-Shop** | Work Order / Operation | CNC Machine / Station | Sequence orders, no dual-booking | Minimize Downtime & Tardy jobs |
| **Field Logistics** | Delivery Package / Pickup | Driver / Van | Weight capacity, shift time windows | Minimize Total Travel Time |

### 3.3. Infeasibility Resolution (Minimal Unsatisfiable Core - MUC)
If a manager asks for 4 workers on a shift where only 2 exist:
1. The solver marks every constraint with an assumption literal ($a_i$).
2. Upon `INFEASIBLE`, the solver queries `model.SufficientAssumptionsForInfeasibility()`.
3. The system maps the returned assumption literals back to the exact user input sentences.
4. The system presents human-readable conflict diagnostics and suggests relaxation options.

---

## 4. Voice Subsystem Architecture
The voice agent allows hands-free scheduling updates from mobile or desk:
* **Audio Ingress**: WebRTC streaming with **Silero VAD** for low-latency voice activity detection and interruption (barge-in) support.
* **Transcription**: Streaming STT (Whisper or Gemini Live Multimodal).
* **Clarification Loop**: If input lacks required parameters (dates, worker IDs, shift types), dialogue engine asks voice follow-up questions before invoking the solver.
* **Audio Egress**: Low-latency streaming TTS (ElevenLabs / Google Cloud TTS) for verbal summaries and conflict warnings.

---

## 5. Worker Outbound Dispatch & Notification Engine (SMS & Call)
Once the solver computes a feasible schedule or emergency reassignment:
1. **Automated SMS & WhatsApp Dispatch**:
   * Uses Twilio / AWS SNS / WhatsApp Business API.
   * Sends shift details directly to worker's mobile: date, location, time window, supervisor.
   * Two-way interactive response: worker replies `"YES"` to accept or `"NO"` to decline.
2. **Automated Outbound Voice Calls**:
   * Uses Twilio Voice / ElevenLabs Conversational Voice API.
   * Dials worker's phone number, speaks the assignment using natural TTS.
   * Interactive voice menu: worker presses `1` (or speaks *"Accept"*) or `2` (*"Decline"*).
3. **Closed-Loop Auto Re-Solve**:
   * If a worker declines or times out: the event automatically marks that worker unavailable for that specific shift slot in the constraint compiler and triggers an incremental OR-Tools CP-SAT re-solve to dispatch a replacement worker without manager intervention.

---

## 6. 3-Tier Role-Based Enterprise UI (Admin, Manager, Worker)

ScheduleFlow includes a unified interactive portal ([index.html](file:///c:/Users/Koushik%20Raj%20Singh/Desktop/Deeplearning%20Project/index.html)) with 3 dedicated dashboards and full cross-role leave & availability workflows:

```mermaid
flowchart TD
    subgraph Admin_Portal ["👑 1. Admin Portal (Super Admin / Ops Lead)"]
        A1["Global Multi-Team Overview (All 3 Teams)"]
        A2["Cross-Department Performance Tracker (Managers & Workers)"]
        A3["Manager Leave Approvals (Sick / Paid / Unpaid)"]
    end

    subgraph Manager_1 ["👔 Manager 1 UI: Sarah Jenkins (Team Alpha - Cloud)"]
        M1_View["Cloud Ops & VM Node Roster (Nodes 1 & 4)"]
        M1_Action["Team Alpha Worker Leave Approvals (Alex, Maya, Jordan, Chloe)"]
        M1_Leave["Own Leave to Admin (Paid/Sick/Unpaid) & Availability"]
        M1_Solve["Cloud Shift Planner (CP-SAT)"]
    end

    subgraph Manager_2 ["👔 Manager 2 UI: David Chen (Team Beta - Edge)"]
        M2_View["Edge IoT & Field Roster (Nodes 2 & 3)"]
        M2_Action["Team Beta Worker Leave Approvals (Liam, Sofia, Marcus, Zoe)"]
        M2_Leave["Own Leave to Admin (Paid/Sick/Unpaid) & Availability"]
        M2_Solve["Edge Field Shift Planner (CP-SAT)"]
    end

    subgraph Manager_3 ["👔 Manager 3 UI: Elena Rostova (Team Gamma - Hybrid)"]
        M3_View["Security & Compliance Roster (Node 5)"]
        M3_Action["Team Gamma Worker Leave Approvals (Daniel, Priya, Lucas, Grace Jr)"]
        M3_Leave["Own Leave to Admin (Paid/Sick/Unpaid) & Availability"]
        M3_Solve["Security Coverage Shift Planner (CP-SAT)"]
    end

    subgraph Worker_Portal ["👷 3. Worker Portal (Field Engineers & Staff)"]
        W1["Availability Submission (Full / Partial / Unavailable)"]
        W2["Leave Application Form (Sick 🤒, Paid 🏖️, Unpaid 📄)"]
        W3["SMS & Automated Notification Inbox"]
    end

    %% Workflows
    W2 -->|"1. Submit Worker Leave"| M1_Action
    M1_Action -->|"2. Decision (Accept/Reject)"| M_SMS["Automated SMS to Worker Phone"]
    M_SMS --> W3

    M1_Leave -->|"3. Submit Manager Leave"| A3
    A3 -->|"4. Decision (Approve/Reject)"| A_SMS["Automated SMS to Manager Phone"]
    A_SMS --> M1_Leave
```

### Role Capabilities Matrix:
| Feature | 👑 Admin UI | 👔 Manager UI (3 Teams) | 👷 Worker UI |
| :--- | :---: | :---: | :---: |
| **Text & Voice AI Agent** | Global Commands + Mic/TTS | Team Commands + Mic/TTS | Leave/Status + Mic/TTS |
| **Anti-Confusion Shield** | Blocks Tricks & Unknown Entities | Blocks Cross-Team & >24h Shifts | Clarifies Ambiguous Leave |
| **Multi-Team Overview** | All 3 Teams | Own Team Only | Assigned Team |
| **Performance Tracking** | Managers + Workers | Own Workers | Personal Trust Score |
| **Worker Leave Approvals** | View All | Accept / Decline with SMS | Apply (Sick/Paid/Unpaid) |
| **Manager Leave Approvals** | Approve / Reject with SMS | Apply to Admin | N/A |
| **Worker Add / Remove** | Full Roster Control (Synced) | Own Team Control (Synced) | N/A |
| **Availability Controls** | Edit Any Worker (Synced) | Edit Team Workers + Own Status | Update Availability (Synced) |
| **Supabase & CSV Sync** | Live DB + Audit Log + CSV Export | Live Team Sync to Supabase | Instant Persistence to DB |
| **Shift Planning Solver** | System Audit | Natural Language Prompt | View Assigned Shifts |
| **SMS Notification Alert** | System Log | Received on Admin Decision | Received on Manager Decision |

---

## 7. Supabase Free PostgreSQL & Live Dataset Sync

ScheduleFlow persists all worker removals, additions, availability updates, leave approvals, and dataset node reassignments in **Supabase (Free Cloud PostgreSQL)** with local browser fallback (`localStorage`):

1. **Create Free Supabase Project**: Open [supabase.com](https://supabase.com) $\rightarrow$ New Project $\rightarrow$ SQL Editor $\rightarrow$ run [supabase_schema.sql](file:///c:/Users/Koushik%20Raj%20Singh/Desktop/Deeplearning%20Project/supabase_schema.sql).
2. **Seed Dataset into Supabase**:
   ```bash
   set SUPABASE_URL=https://your-project-id.supabase.co
   set SUPABASE_KEY=your-anon-or-service-key
   python sync_dataset_supabase.py --push-csv
   ```
3. **Connect UI**: Open [index.html](file:///c:/Users/Koushik%20Raj%20Singh/Desktop/Deeplearning%20Project/index.html) $\rightarrow$ click `🗄️ Local DB` in top bar $\rightarrow$ paste Project URL & Anon Key $\rightarrow$ **Save & Connect**.
4. **Pull Updates Back to Local CSV**:
   ```bash
   python sync_dataset_supabase.py --pull-csv
   ```
   Or click **Export Dataset CSV** inside Admin Portal to download the live updated CSV.

---

## 8. Project Directory Structure

```text
Deeplearning Project/
├── index.html                               # 3-Tier RBAC UI + Text/Voice Agent + Supabase Sync
├── supabase_schema.sql                      # Free Supabase (PostgreSQL) tables & RLS policies
├── sync_dataset_supabase.py                 # Bidirectional CSV <-> Supabase sync CLI
├── ARCHITECTURE.md                          # Comprehensive system architecture documentation
├── README.md                                # Project overview, setup, and pipeline guide
├── final_unified_architecture.jpg           # High-resolution multimodal architecture infographic
├── Final_unified_architecture.png           # PNG architecture diagram
├── Dynamic_Workflow_Scheduling_Dataset.csv  # Workflow & scheduling benchmark dataset
└── _ScheduleFlow—Natural-Language Workforce Scheduling .pdf # Official project requirements
```

---

## 9. Getting Started

### Prerequisites
* Python 3.10+
* Google OR-Tools (`pip install ortools`)
* Pydantic (`pip install pydantic`)
* Web Browser (Chrome, Edge, Firefox) to run `index.html`

### Launching the 3-Tier Portal
Double-click [index.html](file:///c:/Users/Koushik%20Raj%20Singh/Desktop/Deeplearning%20Project/index.html) in your file explorer, or start a local server:
```bash
python -m http.server 8080
# Open http://localhost:8080 in your browser
```

---

## 10. Suggested Development Milestones

1. **Milestone 1**: Synthetic shifts, worker data generator, and baseline OR-Tools CP-SAT formulation.
2. **Milestone 2**: LLM structured constraint extractor with Pydantic validation (zero hallucinations).
3. **Milestone 3**: Minimal Unsatisfiable Core (MUC) analyzer and natural language conflict generator.
4. **Milestone 4**: Interactive schedule grid, visual diff editor, and voice agent integration (WebRTC + VAD + TTS).
5. **Milestone 5**: Evaluation benchmarks (fairness score, hard violation rate, solve latency).

---

## 11. Contributors

* **Koushik Raj Singh** ([@Koushik84](https://github.com/Koushik84) · `koushik.singh@ue-germany.de`)
* **Vishwa Narayanaswamy** ([@vishwanarayanaswamy](https://github.com/vishwanarayanaswamy) · `vishwa.narayanswamy@ue-germany.de`)
