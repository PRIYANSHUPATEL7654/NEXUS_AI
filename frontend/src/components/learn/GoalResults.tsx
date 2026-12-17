import { useEffect, useState } from "react";

import { learnApi } from "../../api/modules";
import type { GoalResults as Results, SkillGap, TopicResult } from "../../module-types";
import { Busy, Empty, FieldError, Status, readableDate } from "../ModuleUi";
import { SourceLink, placeOf } from "../SourcePoints";

const PLACES_SHOWN = 5;

export function TopicResultCard({ result, onOpen }: { result: TopicResult; onOpen: () => void }) {
  return <article>
    <div className="question-head"><strong>{result.topic_title}</strong>{result.standing === "too_few" ? <small>Not enough answers yet</small> : <Status value={result.standing}/>}</div>
    <p>{result.answered === 0 ? "No questions answered." : `${result.correct} of ${result.answered} right the first time.`}
      {result.standing !== "too_few" && ` Last ${Math.min(10, result.answered)}: ${Math.round(result.recent_percent)}%. Next difficulty: ${result.next_difficulty}.`}</p>
    {result.to_read.length > 0 && <><p><strong>Read again</strong></p><ul className="read-again">{result.to_read.slice(0, PLACES_SHOWN).map((place) => <li key={place.question_id}>
      <blockquote>{place.quote}</blockquote><SourceLink documentId={place.document_id} page={place.page_number} quote={place.quote}>{`Open ${placeOf(place) || "in the document"}`}</SourceLink>
    </li>)}</ul></>}
    {result.to_read.length > PLACES_SHOWN && <small>{result.to_read.length - PLACES_SHOWN} more after these.</small>}
    <div><button type="button" className="small-button" onClick={onOpen}>Open topic</button></div>
  </article>;
}

/** Loads fresh results each time it is shown. */
export function GoalResults({ token, goalId, onOpenTopic }: { token: string; goalId: number; onOpenTopic: (id: number) => void }) {
  const [results, setResults] = useState<Results | null>(null);
  const [gaps, setGaps] = useState<SkillGap[]>([]);
  const [error, setError] = useState("");
  useEffect(() => {
    Promise.all([learnApi.results(token, goalId), learnApi.gaps(token, goalId)]).then(([next, nextGaps]) => { setResults(next); setGaps(nextGaps); })
      .catch((caught) => setError(caught instanceof Error ? caught.message : "The results could not be loaded."));
  }, [token, goalId]);

  if (!results) return <div className="panel">{error ? <FieldError message={error}/> : <Busy/>}</div>;
  return <>
    <div className="panel"><div className="panel-heading"><h2>Quiz results</h2></div>
      {results.topics.length === 0 ? <Empty>Add a topic to see results.</Empty> : <div className="result-list">{results.topics.map((item) => <TopicResultCard key={item.topic_id} result={item} onOpen={() => onOpenTopic(item.topic_id)}/>)}</div>}
      <small>A topic is weak when fewer than 60% of your last 10 answers were right, and at least 5 were given. Only your first answer to a question counts.</small>
    </div>
    <div className="two-panel">
      <div className="panel"><div className="panel-heading"><h2>Week by week</h2></div>
        {results.weeks.length === 0 ? <Empty>Nothing studied yet.</Empty> : <table className="week-table"><thead><tr><th>Week from</th><th>Right</th><th>Studied</th></tr></thead>
          <tbody>{results.weeks.map((week) => <tr key={week.week}><td>{readableDate(week.week)}</td><td>{week.answered ? `${week.correct} of ${week.answered}` : "–"}</td><td>{week.study_minutes} min</td></tr>)}</tbody></table>}
      </div>
      <div className="panel"><div className="panel-heading"><h2>Your own levels</h2></div>
        {gaps.every((gap) => gap.gap === 0) ? <Empty>{gaps.length ? "Every topic has reached the level you want." : "No topics yet."}</Empty>
          : <div className="gap-list">{gaps.filter((gap) => gap.gap > 0).map((gap) => <div key={gap.topic_id}><div><strong>{gap.topic_title}</strong><small>{gap.recommended_action}</small></div><b>{gap.gap}% to go</b></div>)}</div>}
      </div>
    </div>
  </>;
}
