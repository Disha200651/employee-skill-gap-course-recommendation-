import { useEffect, useState } from "react";
import {
  api,
  getErrorMessage,
  type QuizResult,
  type SkillQuiz,
} from "../api/client";
import { ErrorBanner, Spinner, SuccessBanner } from "./Feedback";

interface SkillQuizModalProps {
  employeeId: number;
  skillId: string;
  skillName: string;
  onClose: () => void;
  onVerified: (result: QuizResult) => void;
}

export default function SkillQuizModal({
  employeeId,
  skillId,
  skillName,
  onClose,
  onVerified,
}: SkillQuizModalProps) {
  const [quiz, setQuiz] = useState<SkillQuiz | null>(null);
  const [answers, setAnswers] = useState<Record<number, number>>({});
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState<QuizResult | null>(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError("");
    api
      .getSkillQuiz(skillId)
      .then((loaded) => {
        if (!cancelled) setQuiz(loaded);
      })
      .catch((err) => {
        if (!cancelled) setError(getErrorMessage(err));
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [skillId]);

  async function handleSubmit() {
    if (!quiz) return;
    setSubmitting(true);
    setError("");
    try {
      const ordered = quiz.questions.map((_, index) => answers[index] ?? -1);
      const quizResult = await api.submitSkillQuiz(skillId, {
        employee_id: employeeId,
        skill_id: skillId,
        answers: ordered,
      });
      setResult(quizResult);
      onVerified(quizResult);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setSubmitting(false);
    }
  }

  const answeredCount = Object.keys(answers).length;

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label={`Quick skill check: ${skillName}`}>
      <div className="card modal-card quiz-modal">
        <div className="modal-head">
          <div>
            <p className="eyebrow">Quick skill check</p>
            <h2>{skillName}</h2>
            {quiz && (
              <p className="field-hint">
                {quiz.domain} · {quiz.category} · pass mark {quiz.pass_score}%
              </p>
            )}
          </div>
          <button type="button" className="btn btn-ghost btn-small" onClick={onClose}>
            Close
          </button>
        </div>

        <ErrorBanner message={error} onDismiss={() => setError("")} />
        {result && (
          <SuccessBanner
            message={`Score ${result.score}% (${result.correct}/${result.total}). Verified level ${result.verification.verified_effective_proficiency ?? "—"}/5.`}
          />
        )}

        {loading ? (
          <div className="inline-loading">
            <Spinner size={14} /> Loading quiz…
          </div>
        ) : quiz ? (
          <>
            <div className="quiz-list">
              {quiz.questions.map((question, index) => (
                <div className="quiz-question" key={question.id}>
                  <p className="quiz-prompt">
                    <span className="question-index">{index + 1}</span>
                    {question.prompt}
                  </p>
                  <div className="quiz-options">
                    {question.options.map((option, optionIndex) => (
                      <button
                        type="button"
                        key={`${question.id}-${optionIndex}`}
                        className={`quiz-option ${answers[index] === optionIndex ? "active" : ""}`}
                        aria-pressed={answers[index] === optionIndex}
                        disabled={Boolean(result)}
                        onClick={() => setAnswers((prev) => ({ ...prev, [index]: optionIndex }))}
                      >
                        {option}
                      </button>
                    ))}
                  </div>
                </div>
              ))}
            </div>
            <div className="modal-footer">
              <span className="badge badge-neutral">
                {answeredCount}/{quiz.questions.length} answered
              </span>
              {!result ? (
                <button
                  type="button"
                  className="btn btn-primary btn-small"
                  onClick={handleSubmit}
                  disabled={submitting || answeredCount < quiz.questions.length}
                >
                  {submitting ? (
                    <>
                      <Spinner size={14} /> Checking…
                    </>
                  ) : (
                    "Submit quiz"
                  )}
                </button>
              ) : (
                <button type="button" className="btn btn-primary btn-small" onClick={onClose}>
                  Done
                </button>
              )}
            </div>
          </>
        ) : (
          <p className="muted-line">Quiz unavailable. Close and retry.</p>
        )}
      </div>
    </div>
  );
}
