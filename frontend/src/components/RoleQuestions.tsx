import type { RoleQuestionnaire } from "../api/client";
import { Spinner } from "./Feedback";

interface RoleQuestionsProps {
  questionnaire: RoleQuestionnaire | null;
  answers: Record<string, string>;
  weeklyHours: number | null;
  onAnswer: (questionId: string, optionId: string) => void;
  onWeeklyHours: (hours: number) => void;
  disabled?: boolean;
  loading?: boolean;
}

export default function RoleQuestions({
  questionnaire,
  answers,
  weeklyHours,
  onAnswer,
  onWeeklyHours,
  disabled = false,
  loading = false,
}: RoleQuestionsProps) {
  if (loading) {
    return (
      <div className="inline-loading questions-loading">
        <Spinner size={14} />
        Loading role check-in…
      </div>
    );
  }
  if (!questionnaire) {
    return <p className="muted-line">Select a target role to answer the role check-in.</p>;
  }

  return (
    <div className="question-list">
      {questionnaire.questions.map((question, index) => {
        const selected = answers[question.id];
        return (
          <div className="question-row" key={question.id}>
            <div className="question-head">
              <span className="question-index">{index + 1}</span>
              <div>
                <p className="question-prompt">{question.prompt}</p>
                {question.skill_names.length > 0 && (
                  <span className="question-skills">{question.skill_names.join(" · ")}</span>
                )}
              </div>
            </div>
            <div className="question-options" role="group" aria-label={question.prompt}>
              {question.options.map((option) => (
                <button
                  key={option.id}
                  type="button"
                  className={`seg-btn ${selected === option.id ? "active" : ""}`}
                  aria-pressed={selected === option.id}
                  onClick={() => onAnswer(question.id, option.id)}
                  disabled={disabled}
                >
                  {option.label}
                </button>
              ))}
            </div>
          </div>
        );
      })}

      <div className="question-row question-hours">
        <div className="question-head">
          <span className="question-index">◷</span>
          <div>
            <p className="question-prompt">Weekly study time</p>
            <span className="question-skills">Paces your learning path and course fit</span>
          </div>
        </div>
        <div className="question-options" role="group" aria-label="Weekly study time">
          {questionnaire.weekly_hours_options.map((option) => (
            <button
              key={option.id}
              type="button"
              className={`seg-btn ${weeklyHours === option.hours ? "active" : ""}`}
              aria-pressed={weeklyHours === option.hours}
              onClick={() => onWeeklyHours(option.hours)}
              disabled={disabled}
            >
              {option.label}
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}
