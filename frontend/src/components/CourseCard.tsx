import { useEffect, useState } from "react";
import type {
  CourseFeedbackPayload,
  CourseInteraction,
  Recommendation,
} from "../api/client";

export type CourseFeedbackDraft = Omit<CourseFeedbackPayload, "employee_id">;

interface CourseCardProps {
  rec: Recommendation;
  rank: number;
  interaction?: CourseInteraction | null;
  feedbackBusy?: boolean;
  onFeedback?: (rec: Recommendation, payload: CourseFeedbackDraft) => void | Promise<void>;
}

export default function CourseCard({
  rec,
  rank,
  interaction,
  feedbackBusy = false,
  onFeedback,
}: CourseCardProps) {
  const score = Math.max(0, Math.min(100, rec.match_score ?? rec.relevance_score));
  const isHybrid = rec.recommendation_mode.toLowerCase().includes("hybrid");
  const [localStatus, setLocalStatus] = useState<string>(interaction?.status ?? "");
  const [localRating, setLocalRating] = useState<number>(interaction?.rating ?? 0);
  const [boostChecked, setBoostChecked] = useState(false);

  useEffect(() => {
    setLocalStatus(interaction?.status ?? "");
    setLocalRating(interaction?.rating ?? 0);
  }, [interaction]);

  function buildPayload(
    status: "enrolled" | "completed",
    ratingOverride?: number,
  ): CourseFeedbackDraft {
    const nextRating = ratingOverride ?? localRating;
    const payload: CourseFeedbackDraft = { status };
    if (nextRating > 0) payload.rating = nextRating;
    if (status === "completed" && boostChecked && rec.addressed_gap_details.length > 0) {
      payload.skill_boost = Object.fromEntries(
        rec.addressed_gap_details.map((gap) => [gap.skill_id, 4]),
      );
    }
    return payload;
  }

  function submit(status: "enrolled" | "completed", ratingOverride?: number) {
    if (!onFeedback || feedbackBusy) return;
    setLocalStatus(status);
    if (ratingOverride !== undefined) setLocalRating(ratingOverride);
    void onFeedback(rec, buildPayload(status, ratingOverride));
  }

  return (
    <article className="course-card">
      <div className="course-rank" aria-label={`Rank ${rank}`}>
        {String(rank).padStart(2, "0")}
      </div>
      <div className="course-body">
        <div className="course-top">
          <div className="course-heading">
            <h3>
              {rec.url ? (
                <a href={rec.url} target="_blank" rel="noreferrer">
                  {rec.title}
                </a>
              ) : (
                rec.title
              )}
            </h3>
            <p className="course-meta">
              <span>{rec.provider}</span>
              <i>·</i>
              <span>{rec.level}</span>
              <i>·</i>
              <span>{rec.duration_hours}h</span>
              <i>·</i>
              <span className="course-rating">★ {rec.rating.toFixed(1)}</span>
            </p>
          </div>
          <div className="relevance">
            <div className="relevance-value">
              {Math.round(score)}
              <small>%</small>
            </div>
            <span>Match score</span>
          </div>
        </div>

        <div className="relevance-track" aria-hidden="true">
          <span style={{ width: `${score}%` }} />
        </div>

        <p className="match-reason">{rec.explanation || rec.match_reason}</p>

        <div className="course-badges">
          {rec.trend_match && (
            <span className="trend-match-badge">
              ↗ Trend match{rec.trend_badge ? ` · ${rec.trend_badge}` : ""}
            </span>
          )}
          <span className={`mode-badge ${isHybrid ? "mode-hybrid" : "mode-cold"}`}>
            {rec.recommendation_mode}
          </span>
          {rec.peer_count > 0 && rec.peer_rating !== null && (
            <span className="peer-badge">
              ★ {rec.peer_rating.toFixed(1)} · {rec.peer_count} peer{rec.peer_count === 1 ? "" : "s"}
            </span>
          )}
          <span className="course-closes-count">
            Addresses {rec.addressed_skills.length} gap{rec.addressed_skills.length === 1 ? "" : "s"}
          </span>
        </div>

        <div className="tag-row">
          <span className="closes-label">Closes gaps</span>
          {rec.addressed_gap_details.map((gap) => (
            <span
              className={`skill-pill ${
                gap.gap_type === "missing" ? "skill-pill-missing" : "skill-pill-gap"
              }`}
              key={gap.skill_id}
              title={`${gap.gap_type === "missing" ? "Missing" : "Below target"} · weight ${gap.weight}${
                gap.trend_momentum ? ` · ${gap.trend_momentum}` : ""
              }`}
            >
              {gap.name}
              <small>w{gap.weight}</small>
            </span>
          ))}
        </div>

        {onFeedback && (
          <div className="course-feedback">
            <div className="feedback-row">
              <span className="closes-label">Your progress</span>
              <button
                type="button"
                className={`feedback-btn ${localStatus === "enrolled" ? "active" : ""}`}
                aria-pressed={localStatus === "enrolled"}
                disabled={feedbackBusy}
                onClick={() => submit("enrolled")}
              >
                Enrolled
              </button>
              <button
                type="button"
                className={`feedback-btn ${localStatus === "completed" ? "active" : ""}`}
                aria-pressed={localStatus === "completed"}
                disabled={feedbackBusy}
                onClick={() => submit("completed")}
              >
                {localStatus === "completed" ? "Completed ✓" : "Completed"}
              </button>
              {rec.addressed_gap_details.length > 0 && (
                <label className="boost-check" title="Raise covered gap skills to level 4 on completion">
                  <input
                    type="checkbox"
                    checked={boostChecked}
                    onChange={(event) => setBoostChecked(event.target.checked)}
                    disabled={feedbackBusy}
                  />
                  <span>Boost gap skills</span>
                </label>
              )}
              {feedbackBusy && <span className="inline-loading">Saving…</span>}
            </div>
            <div className="feedback-row">
              <span className="closes-label">Rate</span>
              <div className="star-row" role="group" aria-label="Rate this course">
                {[1, 2, 3, 4, 5].map((star) => (
                  <button
                    type="button"
                    key={star}
                    className={`star-btn ${localRating >= star ? "active" : ""}`}
                    aria-label={`Rate ${star} star${star === 1 ? "" : "s"}`}
                    aria-pressed={localRating === star}
                    disabled={feedbackBusy}
                    onClick={() => submit("completed", star)}
                  >
                    {localRating >= star ? "★" : "☆"}
                  </button>
                ))}
              </div>
              {localRating > 0 && <span className="rating-saved">{localRating}/5</span>}
            </div>
          </div>
        )}
      </div>
    </article>
  );
}
