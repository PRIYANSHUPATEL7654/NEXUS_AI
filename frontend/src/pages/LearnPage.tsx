import { useCallback, useEffect, useMemo, useState } from "react";

import { aiApi, type AiStatus } from "../api/ai";
import { learnApi } from "../api/modules";
import { useAuth } from "../auth/AuthContext";
import { GoalHeader, GoalList } from "../components/learn/GoalPanel";
import { GoalResults } from "../components/learn/GoalResults";
import { StudyPlanPanel } from "../components/learn/StudyPlanPanel";
import { TopicList, TopicProgress } from "../components/learn/TopicPanel";
import { TopicQuiz } from "../components/learn/TopicQuiz";
import { TopicTutor } from "../components/learn/TopicTutor";
import { Empty, FieldError, Status, Tabs } from "../components/ModuleUi";
import type { LearningGoal, LearningTopic, QuizReadyDocument } from "../module-types";

type TopicTab = "quiz" | "tutor" | "progress";

/** Hidden parts stay loaded, so an AI request goes on while another tab is open. */
function TopicWorkspace({ token, topic, topics, documents, aiReady, onReload }: {
  token: string; topic: LearningTopic; topics: LearningTopic[]; documents: QuizReadyDocument[]; aiReady: boolean; onReload: () => Promise<void>;
}) {
  const [tab, setTab] = useState<TopicTab>("quiz");
  const [mistake, setMistake] = useState<{ questionId: number } | null>(null);
  return <div className="learn-stack">
    <div className="panel"><div className="detail-title"><div><p className="eyebrow">TOPIC</p><h2>{topic.title}</h2></div><Status value={topic.status}/></div>
      {topic.description && <p className="muted">{topic.description}</p>}
      <Tabs tabs={[["quiz", "Quiz"], ["tutor", "Tutor"], ["progress", "Progress and settings"]]} selected={tab} onSelect={setTab}/></div>
    <div hidden={tab !== "quiz"}><TopicQuiz token={token} topic={topic} aiReady={aiReady} document={documents.find((item) => item.document_id === topic.source_document_id) ?? null}
      onExplain={(questionId) => { setMistake({ questionId }); setTab("tutor"); }}/></div>
    <div hidden={tab !== "tutor"}><TopicTutor token={token} topic={topic} aiReady={aiReady} mistake={mistake}/></div>
    <div hidden={tab !== "progress"}><TopicProgress token={token} topic={topic} topics={topics} documents={documents} onReload={onReload}/></div>
  </div>;
}

type GoalTab = "topics" | "plan" | "results";

export function LearnPage() {
  const { token } = useAuth();
  const [goals, setGoals] = useState<LearningGoal[]>([]);
  const [topics, setTopics] = useState<LearningTopic[]>([]);
  const [documents, setDocuments] = useState<QuizReadyDocument[]>([]);
  const [ai, setAi] = useState<AiStatus | null>(null);
  const [goalId, setGoalId] = useState<number | null>(null);
  const [topicId, setTopicId] = useState<number | null>(null);
  const [tab, setTab] = useState<GoalTab>("topics");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    setError("");
    try {
      const [nextGoals, nextTopics, nextDocuments] = await Promise.all([learnApi.goals(token), learnApi.topics(token), learnApi.readyDocuments(token)]);
      setGoals(nextGoals);
      setTopics([...nextTopics].sort((one, other) => one.id - other.id));
      setDocuments(nextDocuments);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Learn could not be loaded.");
    } finally {
      setLoading(false);
    }
  }, [token]);
  useEffect(() => { void load(); }, [load]);
  // Learn works without AI, so a failed check only hides the AI parts.
  useEffect(() => { if (token) aiApi.status(token).then(setAi).catch(() => setAi(null)); }, [token]);

  const aiReady = !!ai?.available && ai.consented;
  const goal = goals.find((item) => item.id === goalId) ?? goals[0] ?? null;
  const goalTopics = useMemo(() => topics.filter((item) => item.goal_id === goal?.id), [topics, goal?.id]);
  const activeGoals = goals.filter((item) => item.status === "active").length;
  if (!token) return null;
  const topic = goalTopics.find((item) => item.id === topicId) ?? goalTopics[0] ?? null;

  return <section className="module-workspace learn-workspace">
    <header className="page-heading compact"><div><p className="eyebrow">NEXUS LEARN</p><h1>Turn Knowledge into progress</h1><p>Plan what to learn, test yourself on your own documents and see what needs more work.</p></div><span className="status-pill"><i/> {activeGoals} active {activeGoals === 1 ? "goal" : "goals"}</span></header>
    <FieldError message={error}/>
    {ai && !aiReady && <p className="ai-hint">{ai.available ? <>Local AI can write better quizzes, teach a topic and suggest study plans. <a href="#/profile">Allow it in your profile</a>.</> : `${ai.message} Basic quizzes, results and study plans still work.`}</p>}
    <div className="workspace-grid learn-grid">
      <GoalList token={token} goals={goals} selected={goal?.id ?? null} loading={loading} onSelect={setGoalId} onReload={load}/>
      {!goal ? <div className="panel"><Empty>Create a learning goal to begin.</Empty></div> : <div className="workspace-main" key={goal.id}>
        <GoalHeader token={token} goal={goal} onReload={load}/>
        <Tabs tabs={[["topics", "Topics"], ["plan", "Study plan"], ["results", "Results"]]} selected={tab} onSelect={setTab}/>
        <div className="learn-stack" hidden={tab !== "topics"}>
          <TopicList token={token} goalId={goal.id} topics={goalTopics} documents={documents} selected={topic?.id ?? null} onSelect={setTopicId} onReload={load}/>
          {topic && <TopicWorkspace key={topic.id} token={token} topic={topic} topics={goalTopics} documents={documents} aiReady={aiReady} onReload={load}/>}
        </div>
        <div className="learn-stack" hidden={tab !== "plan"}><StudyPlanPanel token={token} goalId={goal.id} topics={goalTopics} aiReady={aiReady} visible={tab === "plan"} onTopicsChanged={load}/></div>
        {tab === "results" && <div className="learn-stack"><GoalResults token={token} goalId={goal.id} onOpenTopic={(id) => { setTopicId(id); setTab("topics"); }}/></div>}
      </div>}
    </div>
  </section>;
}
