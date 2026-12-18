import { useCallback, useEffect, useState, type FormEvent } from "react";

import { aiApi, type AiStatus, type PlanOutcome } from "../api/ai";
import { ApiError } from "../api/client";
import { createImport, listImports, uploadFile, waitForImport, workApi } from "../api/modules";
import { useAuth } from "../auth/AuthContext";
import { AiProgress } from "../components/AiProgress";
import { Busy, Empty, FieldError, Notice, Status, Tabs, minuteRange, minutes, readableDate } from "../components/ModuleUi";
import { AskWork } from "../components/work/AskWork";

const failedImports = (count: number) => count === 0 ? "No failed Work imports." : `${count} failed Work ${count === 1 ? "import" : "imports"}.`;
import { PlanReview } from "../components/work/PlanReview";
import { PlanWithAi } from "../components/work/PlanWithAi";
import { TodayPanel } from "../components/work/TodayPanel";
import { useAiJob } from "../lib/useAiJob";
import type { ImportJob, ProjectStatus, TaskStatus, WorkEstimate, WorkPlan, WorkPlanDetail, WorkProject, WorkTask } from "../module-types";

type WorkTab = "today" | "projects" | "plan" | "ask";
const TABS: [WorkTab, string][] = [["today", "Today"], ["projects", "Projects and tasks"], ["plan", "Plans"], ["ask", "Ask"]];
const MINUTES_KEY = "nexus.work.minutesPerDay";
const STATUSES: [TaskStatus, string][] = [["backlog", "Backlog"], ["planned", "Planned"], ["in_progress", "In progress"], ["blocked", "Blocked"], ["completed", "Completed"], ["cancelled", "Cancelled"]];
const messageOf = (error: unknown) => error instanceof ApiError || error instanceof Error ? error.message : "The Work request failed.";
const savedMinutes = () => { const value = Number(window.localStorage.getItem(MINUTES_KEY)); return value >= 15 && value <= 960 ? value : 240; };

function TaskRow({ task, names, canSplit, splitting, onUpdate, onDelete, onSplit }: {
  task: WorkTask; names: Map<number, string>; canSplit: boolean; splitting: boolean;
  onUpdate: (task: WorkTask, payload: unknown) => Promise<void>; onDelete: (task: WorkTask) => Promise<void>; onSplit: (task: WorkTask) => void;
}) {
  const [actual, setActual] = useState(task.actual_minutes === null ? "" : String(task.actual_minutes));
  const done = task.status === "completed";
  const after = task.dependencies.map((id) => names.get(id)).filter(Boolean);
  return <article className={task.parent_task_id ? "subtask" : undefined}>
    <div className="task-check"><button aria-label={`Mark ${task.title} ${done ? "not done" : "done"}`} className={done ? "complete" : ""} onClick={() => void onUpdate(task, { status: done ? "in_progress" : "completed" })}>{done ? "✓" : ""}</button></div>
    <div><strong>{task.title}</strong>
      <small>{[task.milestone, task.due_date ? `Due ${readableDate(task.due_date)}` : "No due date", `P${task.priority}`, minuteRange(task.estimated_minutes_low, task.estimated_minutes_high), after.length > 0 && `After: ${after.join(", ")}`].filter(Boolean).join(" · ")}</small>
      <div className="actual-time">
        <input aria-label={`Actual minutes for ${task.title}`} type="number" min="0" placeholder="Actual min" value={actual} onChange={(event) => setActual(event.target.value)}/>
        <button className="secondary-button" disabled={actual === ""} onClick={() => void onUpdate(task, { actual_minutes: Number(actual) })}>Save time</button>
        {canSplit && !done && task.status !== "cancelled" && <button className="secondary-button" disabled={splitting} onClick={() => onSplit(task)}>Split into steps</button>}
      </div>
    </div>
    <select aria-label={`Status for ${task.title}`} value={task.status} onChange={(event) => void onUpdate(task, { status: event.target.value })}>{STATUSES.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select>
    <button className="icon-button danger" aria-label={`Delete ${task.title}`} onClick={() => void onDelete(task)}>×</button>
  </article>;
}

/** Parents first, each followed by its subtasks. */
function inOrder(tasks: WorkTask[]): WorkTask[] {
  const children = new Map<number, WorkTask[]>();
  const ids = new Set(tasks.map((task) => task.id));
  for (const task of tasks) if (task.parent_task_id && ids.has(task.parent_task_id)) children.set(task.parent_task_id, [...children.get(task.parent_task_id) || [], task]);
  const ordered: WorkTask[] = [];
  const add = (task: WorkTask) => { ordered.push(task); (children.get(task.id) || []).forEach(add); };
  tasks.filter((task) => !task.parent_task_id || !ids.has(task.parent_task_id)).forEach(add);
  return ordered;
}

export function WorkPage() {
  const { token } = useAuth();
  const [tab, setTab] = useState<WorkTab>("today");
  const [minutesPerDay, setMinutesPerDay] = useState(savedMinutes);
  const [version, setVersion] = useState(0);
  const [ai, setAi] = useState<AiStatus | null>(null);
  const [projects, setProjects] = useState<WorkProject[]>([]), [tasks, setTasks] = useState<WorkTask[]>([]), [plans, setPlans] = useState<WorkPlan[]>([]);
  const [plan, setPlan] = useState<WorkPlanDetail | null>(null), [imports, setImports] = useState<ImportJob[]>([]), [estimate, setEstimate] = useState<WorkEstimate | null>(null);
  const [projectId, setProjectId] = useState<number | null>(null), [taskFilter, setTaskFilter] = useState(""), [loading, setLoading] = useState(true), [busy, setBusy] = useState(""), [error, setError] = useState(""), [success, setSuccess] = useState("");
  const [projectTitle, setProjectTitle] = useState(""), [projectDescription, setProjectDescription] = useState(""), [clientName, setClientName] = useState(""), [projectDue, setProjectDue] = useState("");
  const [taskTitle, setTaskTitle] = useState(""), [taskDescription, setTaskDescription] = useState(""), [taskStatus, setTaskStatus] = useState<TaskStatus>("planned"), [taskPriority, setTaskPriority] = useState(3), [taskComplexity, setTaskComplexity] = useState(3), [taskDue, setTaskDue] = useState(""), [low, setLow] = useState(30), [high, setHigh] = useState(60), [taskNotes, setTaskNotes] = useState(""), [dependencies, setDependencies] = useState<number[]>([]);
  const [file, setFile] = useState<File | null>(null), [planProject, setPlanProject] = useState(""), [fallbackTitle, setFallbackTitle] = useState("Imported work plan");
  const selectedProject = projects.find((item) => item.id === projectId) || null;
  const flash = (value: string) => { setSuccess(value); window.setTimeout(() => setSuccess(""), 3500); };
  const aiReady = !!ai?.available && ai.consented;

  const load = useCallback(async () => {
    if (!token) return;
    setLoading(true); setError("");
    try {
      const [p, t, pl, j] = await Promise.all([workApi.projects(token), workApi.tasks(token, projectId || undefined, taskFilter), workApi.plans(token), listImports(token, "work")]);
      setProjects(p); setTasks(t); setPlans(pl); setImports(j);
      setProjectId((current) => current && p.some((x) => x.id === current) ? current : p[0]?.id ?? null);
      setVersion((value) => value + 1);
    } catch (e) { setError(messageOf(e)); } finally { setLoading(false); }
  }, [token, projectId, taskFilter]);
  useEffect(() => { void load(); }, [load]);
  useEffect(() => { if (!token || !projectId) { setEstimate(null); return; } workApi.estimate(token, projectId).then(setEstimate).catch((e) => setError(messageOf(e))); }, [token, projectId, tasks]);
  // Work runs without AI, so a failed check only hides the AI parts.
  useEffect(() => { if (token) aiApi.status(token).then(setAi).catch(() => setAi(null)); }, [token]);

  const splitJob = useAiJob<PlanOutcome>(token || "", (done, caught) => {
    if (caught) setError(messageOf(caught));
    else if (done?.status === "succeeded" && done.result) void openPlan(done.result.plan_id);
    else if (done?.status === "failed") setError(done.error || "The task could not be split.");
  });

  function chooseMinutes(value: number) { setMinutesPerDay(value); window.localStorage.setItem(MINUTES_KEY, String(value)); }
  async function act(label: string, action: () => Promise<void>, done?: string) {
    setBusy(label);
    try { await action(); if (done) flash(done); } catch (e) { setError(messageOf(e)); } finally { setBusy(""); }
  }

  if (!token) return null;
  const names = new Map(tasks.map((task) => [task.id, task.title]));

  async function createProject(event: FormEvent) {
    event.preventDefault();
    await act("Creating project…", async () => {
      const project = await workApi.createProject(token!, { title: projectTitle, description: projectDescription || null, client_name: clientName || null, status: "planned", due_date: projectDue || null });
      setProjectTitle(""); setProjectDescription(""); setClientName(""); setProjectDue("");
      await load(); setProjectId(project.id);
    }, "Project created.");
  }
  const updateProject = (payload: unknown) => act("Updating project…", async () => { await workApi.updateProject(token!, selectedProject!.id, payload); await load(); }, "Project updated.");
  async function createTask(event: FormEvent) {
    event.preventDefault();
    if (!projectId) return;
    await act("Creating task…", async () => {
      await workApi.createTask(token!, projectId, { title: taskTitle, description: taskDescription || null, parent_task_id: null, status: taskStatus, priority: taskPriority, complexity: taskComplexity, due_date: taskDue || null, estimated_minutes_low: low, estimated_minutes_high: high, dependencies, notes: taskNotes || null });
      setTaskTitle(""); setTaskDescription(""); setTaskNotes(""); setDependencies([]);
      await load();
    }, "Task created.");
  }
  const updateTask = (task: WorkTask, payload: unknown) => act("Updating task…", async () => { await workApi.updateTask(token!, task.id, payload); await load(); }, "Task updated.");
  async function deleteTask(task: WorkTask) {
    if (!window.confirm(`Delete task “${task.title}”${task.parent_task_id === null && tasks.some((item) => item.parent_task_id === task.id) ? " and its subtasks" : ""}?`)) return;
    await act("Deleting task…", async () => { await workApi.deleteTask(token!, task.id); await load(); }, "Task deleted.");
  }
  function splitTask(task: WorkTask) {
    setError("");
    aiApi.splitTask(token!, task.id).then(splitJob.setJob).catch((e) => setError(messageOf(e)));
  }
  async function importPlan(event: FormEvent) {
    event.preventDefault();
    if (!file) return;
    await act("Uploading and reading the work document…", async () => {
      const stored = await uploadFile(token!, file);
      const job = await createImport(token!, stored.id, "work");
      const ready = await waitForImport(token!, job.id, (value) => setBusy(`Work import: ${value.status.replaceAll("_", " ")}…`));
      if (ready.status === "failed") throw new Error(ready.failure_reason || "Work document extraction failed.");
      setPlan(await workApi.fromImport(token!, ready.id, planProject ? Number(planProject) : null, fallbackTitle));
      setFile(null); await load();
    }, "Editable work-plan draft created.");
  }
  async function openPlan(id: number) { await act("Loading plan review…", async () => { setPlan(await workApi.plan(token!, id)); setTab("plan"); await load(); }); }
  const saveDraft = (id: number, payload: unknown) => act("Saving task draft…", async () => { await workApi.updateDraft(token!, id, payload); setPlan(await workApi.plan(token!, plan!.id)); }, "Task draft updated.");
  async function deleteDraft(id: number) {
    if (!window.confirm("Remove this proposed task from the plan?")) return;
    await act("Removing task draft…", async () => { await workApi.deleteDraft(token!, id); setPlan(await workApi.plan(token!, plan!.id)); }, "Task draft removed.");
  }
  const approvePlan = () => act("Approving plan and creating tasks…", async () => {
    const result = await workApi.approve(token!, plan!.id, true);
    setPlan(null); setProjectId(result.project_id); setTab("projects"); await load();
    flash(`${result.tasks_created} ${result.tasks_created === 1 ? "task" : "tasks"} created.`);
  });
  async function cancelPlan() {
    if (!window.confirm("Cancel this plan and discard all draft tasks?")) return;
    await act("Cancelling plan…", async () => { await workApi.cancel(token!, plan!.id); setPlan(null); await load(); }, "Work plan cancelled.");
  }

  const awaiting = plans.filter((item) => item.status === "awaiting_review").length;
  return <section className="module-workspace work-workspace">
    <header className="page-heading compact"><div><p className="eyebrow">NEXUS WORK</p><h1>Plan, prioritise and finish</h1><p>NEXUS works out today's plan, risks and progress from your tasks. Local AI can draft plans and split tasks; you approve every change.</p></div>
      {awaiting > 0 && <button className="status-pill" onClick={() => setTab("plan")}><i/> {awaiting} {awaiting === 1 ? "plan waits" : "plans wait"} for review</button>}</header>
    <FieldError message={error}/>{success && <Notice kind="success">{success}</Notice>}{busy && <Busy label={busy}/>}
    {splitJob.job && splitJob.active && <AiProgress token={token} job={splitJob.job} onChange={splitJob.setJob} onError={(e) => setError(messageOf(e))} describe={() => "Splitting the task into steps on this computer."}/>}
    <Tabs tabs={TABS} selected={tab} onSelect={setTab}/>

    {tab === "today" && <TodayPanel token={token} minutesPerDay={minutesPerDay} onMinutes={chooseMinutes} version={version}/>}

    <div hidden={tab !== "projects"} className="workspace-grid">
      <aside className="panel workspace-sidebar"><div className="panel-heading"><h2>Projects</h2><button className="icon-button" aria-label="Reload projects" onClick={() => void load()}>↻</button></div>
        {loading && projects.length === 0 ? <Busy/> : projects.length === 0 ? <Empty>Create a project, or approve a plan.</Empty>
          : <div className="record-list">{projects.map((project) => <button className={projectId === project.id ? "record-row active" : "record-row"} key={project.id} onClick={() => setProjectId(project.id)}><strong>{project.title}</strong><small>{project.client_name || "Personal project"}</small><Status value={project.status}/></button>)}</div>}
        <form className="mini-form" onSubmit={createProject}><h3>New project</h3>
          <label><span>Title</span><input minLength={2} required value={projectTitle} onChange={(e) => setProjectTitle(e.target.value)}/></label>
          <label><span>Description</span><textarea rows={2} value={projectDescription} onChange={(e) => setProjectDescription(e.target.value)}/></label>
          <label><span>Client (optional)</span><input value={clientName} onChange={(e) => setClientName(e.target.value)}/></label>
          <label><span>Due date</span><input type="date" value={projectDue} onChange={(e) => setProjectDue(e.target.value)}/></label>
          <button className="primary-button full">Create project</button></form>
      </aside>
      <div className="workspace-main">{selectedProject ? <>
        <div className="panel"><div className="detail-title"><div><p className="eyebrow">SELECTED PROJECT</p><h2>{selectedProject.title}</h2></div><Status value={selectedProject.status}/></div>
          <p className="muted">{selectedProject.description || "No project description"}</p>
          <div className="action-row"><select aria-label="Project status" value={selectedProject.status} onChange={(e) => void updateProject({ status: e.target.value as ProjectStatus })}><option value="planned">Planned</option><option value="in_progress">In progress</option><option value="blocked">Blocked</option><option value="completed">Completed</option><option value="cancelled">Cancelled</option></select>
            {estimate && <span className="estimate-chip">{estimate.pending_task_count} pending · {minuteRange(estimate.estimated_minutes_low, estimate.estimated_minutes_high)}</span>}</div></div>
        <form className="panel module-form" onSubmit={createTask}><div className="panel-heading"><h2>Add task</h2></div>
          <div className="form-grid two"><label><span>Task title</span><input required minLength={2} value={taskTitle} onChange={(e) => setTaskTitle(e.target.value)}/></label><label><span>Due date</span><input type="date" value={taskDue} onChange={(e) => setTaskDue(e.target.value)}/></label></div>
          <label><span>Description</span><textarea rows={2} value={taskDescription} onChange={(e) => setTaskDescription(e.target.value)}/></label>
          <div className="editable-grid">
            <label><span>Status</span><select value={taskStatus} onChange={(e) => setTaskStatus(e.target.value as TaskStatus)}>{STATUSES.slice(0, 5).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
            <label><span>Priority</span><input type="number" min="1" max="5" value={taskPriority} onChange={(e) => setTaskPriority(Number(e.target.value))}/></label>
            <label><span>Complexity</span><input type="number" min="1" max="5" value={taskComplexity} onChange={(e) => setTaskComplexity(Number(e.target.value))}/></label>
            <label><span>Low estimate (min)</span><input type="number" min="1" value={low} onChange={(e) => setLow(Number(e.target.value))}/></label>
            <label><span>High estimate (min)</span><input type="number" min="1" value={high} onChange={(e) => setHigh(Number(e.target.value))}/></label>
            <label><span>Depends on</span><select multiple value={dependencies.map(String)} onChange={(e) => setDependencies(Array.from(e.target.selectedOptions, (o) => Number(o.value)))}>{tasks.filter((t) => t.project_id === projectId).map((t) => <option value={t.id} key={t.id}>{t.title}</option>)}</select></label>
          </div>
          <label><span>Notes</span><input value={taskNotes} onChange={(e) => setTaskNotes(e.target.value)}/></label>
          <button className="primary-button">Add task</button></form>
        <section className="panel"><div className="panel-heading"><h2>Project tasks</h2><select aria-label="Show tasks with status" value={taskFilter} onChange={(e) => setTaskFilter(e.target.value)}><option value="">All statuses</option>{STATUSES.slice(1, 5).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></div>
          {tasks.length === 0 ? <Empty>No tasks match this project and filter.</Empty>
            : <div className="task-list">{inOrder(tasks).map((task) => <TaskRow task={task} key={task.id} names={names} canSplit={aiReady} splitting={splitJob.active} onUpdate={updateTask} onDelete={deleteTask} onSplit={splitTask}/>)}</div>}</section>
      </> : <div className="panel"><Empty>Select or create a project. An approved plan can also create one.</Empty></div>}</div>
    </div>

    <div hidden={tab !== "plan"} className="work-stack">
      {plan && <PlanReview plan={plan} onSave={saveDraft} onDelete={deleteDraft} onApprove={() => void approvePlan()} onCancel={() => void cancelPlan()} onClose={() => setPlan(null)}/>}
      <PlanWithAi token={token} ai={ai} projects={projects} minutesPerDay={minutesPerDay} onPlan={(id) => void openPlan(id)}/>
      <div className="panel"><div className="panel-heading"><div><p className="eyebrow">WITHOUT AI</p><h2>Import an assignment</h2></div></div>
        <form onSubmit={importPlan}><label><span>PDF, DOCX, TXT or spreadsheet</span><input required type="file" accept=".pdf,.docx,.txt,.md,.csv,.xlsx" onChange={(e) => setFile(e.target.files?.[0] || null)}/></label>
          <div className="form-grid two"><label><span>Add tasks to</span><select value={planProject} onChange={(e) => setPlanProject(e.target.value)}><option value="">Create a project after approval</option>{projects.map((p) => <option value={p.id} key={p.id}>{p.title}</option>)}</select></label><label><span>Fallback project title</span><input minLength={2} value={fallbackTitle} onChange={(e) => setFallbackTitle(e.target.value)}/></label></div>
          <button className="primary-button" disabled={!file}>Upload and create draft plan</button></form>
        <small className="muted">Rules read action lines and dates. {failedImports(imports.filter((i) => i.status === "failed").length)}</small></div>
      <section className="panel"><div className="panel-heading"><div><p className="eyebrow">PLAN HISTORY</p><h2>Work plans</h2></div><span>{plans.length}</span></div>
        {plans.length === 0 ? <Empty>No plans yet.</Empty>
          : <div className="compact-list">{plans.map((item) => <button key={item.id} onClick={() => void openPlan(item.id)}><div><strong>{item.proposed_project_title}</strong><small>{readableDate(item.created_at)} · {item.source === "document" ? "Rules" : "Local AI"} · {minuteRange(item.estimated_minutes_low, item.estimated_minutes_high)}</small></div><Status value={item.status}/></button>)}</div>}</section>
    </div>

    <div hidden={tab !== "ask"}><AskWork token={token} ai={ai} minutesPerDay={minutesPerDay}/></div>
  </section>;
}
