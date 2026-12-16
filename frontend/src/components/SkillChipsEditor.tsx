import { useMemo, useState } from "react";
import type { SkillProficiency, TaxonomySkill } from "../api/client";

export function proficiencyLabel(value: number): string {
  if (value <= 2) return "Beginner";
  if (value < 4) return "Intermediate";
  return "Advanced";
}

export function serializeSkills(skills: SkillProficiency[]): string {
  return skills
    .map((skill) => `${skill.name}:${Number(skill.proficiency.toFixed(1))}`)
    .join("; ");
}

export function withProficiency(skill: SkillProficiency, proficiency: number): SkillProficiency {
  const value = Math.max(1, Math.min(5, Math.round(proficiency)));
  return {
    ...skill,
    proficiency: value,
    normalized_proficiency: value / 5,
    proficiency_level: proficiencyLabel(value),
  };
}

interface SkillChipsEditorProps {
  skills: SkillProficiency[];
  taxonomy: TaxonomySkill[];
  onChange: (next: SkillProficiency[]) => void;
  disabled?: boolean;
}

export default function SkillChipsEditor({ skills, taxonomy, onChange, disabled = false }: SkillChipsEditorProps) {
  const [query, setQuery] = useState("");
  const selectedIds = useMemo(() => new Set(skills.map((skill) => skill.skill_id)), [skills]);
  const suggestions = useMemo(() => {
    const text = query.trim().toLowerCase();
    if (!text) return [];
    return taxonomy
      .filter((item) => !selectedIds.has(item.id))
      .filter(
        (item) =>
          item.name.toLowerCase().includes(text) || item.category.toLowerCase().includes(text),
      )
      .slice(0, 6);
  }, [query, taxonomy, selectedIds]);

  function addSkill(skill: TaxonomySkill) {
    onChange([
      ...skills,
      {
        skill_id: skill.id,
        name: skill.name,
        category: skill.category,
        proficiency: 3,
        normalized_proficiency: 0.6,
        proficiency_level: "Intermediate",
        match_method: "manual",
        match_score: 100,
      },
    ]);
    setQuery("");
  }

  function handleAdd() {
    const text = query.trim().toLowerCase();
    if (!text) return;
    const exact = suggestions.find((item) => item.name.toLowerCase() === text);
    const pick = exact ?? suggestions[0];
    if (pick) addSkill(pick);
  }

  function updateProficiency(skillId: string, value: number) {
    onChange(
      skills.map((skill) =>
        skill.skill_id === skillId ? withProficiency(skill, value) : skill,
      ),
    );
  }

  function removeSkill(skillId: string) {
    onChange(skills.filter((skill) => skill.skill_id !== skillId));
  }

  return (
    <div className="skill-editor">
      {skills.length === 0 ? (
        <p className="muted-line">No skills yet. Extract from a resume or add skills below.</p>
      ) : (
        <div className="skill-chips" aria-label="Editable skills">
          {skills.map((skill) => (
            <div className="skill-chip" key={skill.skill_id} title={skill.category}>
              <span className="skill-chip-name">{skill.name}</span>
              <select
                value={Math.round(skill.proficiency)}
                onChange={(event) => updateProficiency(skill.skill_id, Number(event.target.value))}
                disabled={disabled}
                aria-label={`${skill.name} proficiency`}
              >
                <option value={1}>1 · Beginner</option>
                <option value={2}>2 · Basic</option>
                <option value={3}>3 · Intermediate</option>
                <option value={4}>4 · Advanced</option>
                <option value={5}>5 · Expert</option>
              </select>
              <button
                type="button"
                className="skill-chip-remove"
                onClick={() => removeSkill(skill.skill_id)}
                disabled={disabled}
                aria-label={`Remove ${skill.name}`}
              >
                ×
              </button>
            </div>
          ))}
        </div>
      )}

      <div className="skill-add">
        <div className="skill-add-row">
          <input
            type="text"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter") {
                event.preventDefault();
                handleAdd();
              }
            }}
            placeholder="Add a skill — e.g. FastAPI, Docker, Playwright"
            aria-label="Search and add a skill"
            disabled={disabled}
          />
          <button
            type="button"
            className="btn btn-ghost btn-small"
            onClick={handleAdd}
            disabled={disabled || suggestions.length === 0}
          >
            Add
          </button>
        </div>
        {query.trim() && (
          <div className="skill-suggestions">
            {suggestions.length > 0 ? (
              suggestions.map((item) => (
                <button
                  type="button"
                  className="suggestion-btn"
                  key={item.id}
                  onClick={() => addSkill(item)}
                  disabled={disabled}
                >
                  <strong>{item.name}</strong>
                  <small>{item.category}</small>
                </button>
              ))
            ) : (
              <span className="muted-line">No matching canonical skill.</span>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
