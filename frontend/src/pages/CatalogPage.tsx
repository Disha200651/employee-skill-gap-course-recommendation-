import { useEffect, useState, type FormEvent } from "react";
import {
  api,
  ApiError,
  getErrorMessage,
  type Course,
  type EvaluationMetrics,
  type ImportErrorItem,
  type ImportResult,
  type JobRole,
  type RoleSkillInput,
  type SkillTaxonomy,
  type TaxonomySkill,
} from "../api/client";
import {
  EmptyState,
  ErrorBanner,
  PanelSkeleton,
  Spinner,
  SuccessBanner,
} from "../components/Feedback";
import { IconPlus, IconUpload } from "../components/Icons";

type CatalogTab = "roles" | "skills" | "courses" | "import" | "evaluation";

interface MessageProps {
  onError: (message: string) => void;
  onNotice: (message: string) => void;
  clearMessages: () => void;
}

function splitList(value: string): string[] {
  return value
    .split(/[;,\n]/)
    .map((item) => item.trim())
    .filter(Boolean);
}

function parseRequiredSkills(text: string): RoleSkillInput[] {
  const parts = text
    .split(";")
    .map((part) => part.trim())
    .filter(Boolean);
  if (parts.length === 0) {
    throw new Error("Add at least one required skill as Skill:weight:target.");
  }
  return parts.map((part) => {
    const bits = part.split(":").map((bit) => bit.trim());
    if (bits.length !== 3 || !bits[0]) {
      throw new Error(`"${part}" must use Skill:weight:target format.`);
    }
    const weight = Number(bits[1]);
    const target = Number(bits[2]);
    if (!Number.isInteger(weight) || weight < 1 || weight > 5) {
      throw new Error(`Weight for ${bits[0]} must be a whole number from 1 to 5.`);
    }
    if (!Number.isFinite(target) || target < 1 || target > 5) {
      throw new Error(`Target level for ${bits[0]} must be from 1 to 5.`);
    }
    return { skill: bits[0], weight, target_proficiency: target };
  });
}

function levelBadge(level: string): string {
  if (level === "Beginner") return "badge-emerald";
  if (level === "Advanced") return "badge-terracotta";
  return "badge-amber";
}

function extractImportErrors(error: unknown): ImportErrorItem[] {
  if (!(error instanceof ApiError)) return [];
  const detail = error.detail;
  if (detail && typeof detail === "object" && "errors" in detail) {
    const errors = (detail as { errors?: unknown }).errors;
    if (Array.isArray(errors)) {
      return errors.filter(
        (item): item is ImportErrorItem =>
          Boolean(item) && typeof item === "object" && "message" in (item as Record<string, unknown>),
      );
    }
  }
  return [];
}

// ---------------------------------------------------------------------------
// Roles
// ---------------------------------------------------------------------------
interface RolesPanelProps extends MessageProps {
  roles: JobRole[];
  loading: boolean;
  onCreated: (role: JobRole) => void;
}

function RolesPanel({ roles, loading, onCreated, onError, onNotice, clearMessages }: RolesPanelProps) {
  const [showForm, setShowForm] = useState(false);
  const [title, setTitle] = useState("");
  const [department, setDepartment] = useState("");
  const [seniority, setSeniority] = useState("Mid-Level");
  const [summary, setSummary] = useState("");
  const [requiredText, setRequiredText] = useState("");
  const [preferredText, setPreferredText] = useState("");
  const [submitting, setSubmitting] = useState(false);

  function resetForm() {
    setTitle("");
    setDepartment("");
    setSeniority("Mid-Level");
    setSummary("");
    setRequiredText("");
    setPreferredText("");
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    clearMessages();

    let requiredSkills: RoleSkillInput[];
    try {
      requiredSkills = parseRequiredSkills(requiredText);
    } catch (err) {
      onError(getErrorMessage(err));
      return;
    }

    setSubmitting(true);
    try {
      const role = await api.createRole({
        title: title.trim(),
        department: department.trim(),
        seniority_level: seniority,
        summary: summary.trim(),
        required_skills: requiredSkills,
        preferred_skills: splitList(preferredText),
      });
      onCreated(role);
      onNotice(`Role added: ${role.title}`);
      resetForm();
      setShowForm(false);
    } catch (err) {
      onError(getErrorMessage(err));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <>
      <div className="panel-head">
        <div>
          <p className="eyebrow">Role library</p>
          <h2>Job roles</h2>
        </div>
        <button
          type="button"
          className="btn btn-primary btn-small"
          onClick={() => {
            clearMessages();
            setShowForm((value) => !value);
          }}
        >
          <IconPlus size={16} />
          {showForm ? "Close form" : "Add role"}
        </button>
      </div>

      {showForm && (
        <form className="card catalog-form" onSubmit={handleSubmit}>
          <div className="form-grid">
            <label className="field">
              <span>Role title</span>
              <input
                type="text"
                value={title}
                onChange={(event) => setTitle(event.target.value)}
                placeholder="Platform Engineer"
                minLength={2}
                maxLength={140}
                required
              />
            </label>

            <label className="field">
              <span>Department</span>
              <input
                type="text"
                value={department}
                onChange={(event) => setDepartment(event.target.value)}
                placeholder="Engineering"
                maxLength={120}
                required
              />
            </label>

            <label className="field">
              <span>Seniority</span>
              <select value={seniority} onChange={(event) => setSeniority(event.target.value)}>
                <option value="Junior">Junior</option>
                <option value="Mid-Level">Mid-Level</option>
                <option value="Senior">Senior</option>
                <option value="Lead">Lead</option>
              </select>
            </label>

            <label className="field">
              <span>Summary</span>
              <input
                type="text"
                value={summary}
                onChange={(event) => setSummary(event.target.value)}
                placeholder="One-line role scope"
                maxLength={300}
              />
            </label>

            <label className="field span-2">
              <span>Required skills</span>
              <textarea
                className="code-input"
                value={requiredText}
                onChange={(event) => setRequiredText(event.target.value)}
                rows={3}
                spellCheck={false}
                placeholder="Python:5:4; REST APIs:4:4; Docker:3:3"
                required
              />
            </label>

            <label className="field span-2">
              <span>Preferred skills</span>
              <input
                type="text"
                value={preferredText}
                onChange={(event) => setPreferredText(event.target.value)}
                placeholder="Redis; Kafka; CI/CD"
              />
            </label>
          </div>

          <p className="field-hint">
            Required format: <code>Skill:weight:target</code>. Weights 1–5; target proficiency 1–5.
            Type any skill name you need. New skills are added to the taxonomy automatically (category
            <strong>General</strong>) and appear in the <strong>Skills</strong> tab.
          </p>

          <div className="form-actions">
            <button
              type="button"
              className="btn btn-ghost btn-small"
              onClick={() => {
                resetForm();
                setShowForm(false);
                clearMessages();
              }}
            >
              Cancel
            </button>
            <button type="submit" className="btn btn-primary btn-small" disabled={submitting}>
              {submitting ? (
                <>
                  <Spinner size={15} />
                  Saving…
                </>
              ) : (
                "Save role"
              )}
            </button>
          </div>
        </form>
      )}

      {loading ? (
        <PanelSkeleton rows={4} />
      ) : roles.length === 0 ? (
        <EmptyState title="No job roles" hint="Add a role to define required skills and weights." />
      ) : (
        <div className="role-grid">
          {roles.map((role) => (
            <article className="card role-card" key={role.id}>
              <div className="role-card-head">
                <div>
                  <span className="badge badge-neutral">{role.code}</span>
                  <h3>{role.title}</h3>
                  <p className="role-meta">
                    {role.department || "General"} · {role.seniority_level}
                  </p>
                </div>
                <span className="role-weight-total">
                  {role.required_skills.length} required
                </span>
              </div>

              {role.summary && <p className="role-summary">{role.summary}</p>}

              <div className="role-skills">
                <span className="mini-label">Required</span>
                <div className="pill-wrap">
                  {role.required_skills.map((skill) => (
                    <span
                      className="skill-pill skill-pill-matched"
                      key={skill.skill_id}
                      title={`${skill.category} · weight ${skill.weight} · target ${skill.target_proficiency}/5`}
                    >
                      {skill.name}
                      <small>
                        w{skill.weight} · target {skill.target_proficiency}
                      </small>
                    </span>
                  ))}
                </div>
              </div>

              {role.preferred_skills.length > 0 && (
                <div className="role-skills">
                  <span className="mini-label">Preferred</span>
                  <div className="pill-wrap">
                    {role.preferred_skills.map((skill) => (
                      <span className="skill-pill skill-pill-soft" key={skill.skill_id}>
                        {skill.name}
                      </span>
                    ))}
                  </div>
                </div>
              )}
            </article>
          ))}
        </div>
      )}
    </>
  );
}

// ---------------------------------------------------------------------------
// Skills
// ---------------------------------------------------------------------------
interface SkillsPanelProps extends MessageProps {
  taxonomy: SkillTaxonomy | null;
  loading: boolean;
  onCreated: (skill: TaxonomySkill) => void;
}

function SkillsPanel({ taxonomy, loading, onCreated, onError, onNotice, clearMessages }: SkillsPanelProps) {
  const [showForm, setShowForm] = useState(false);
  const [name, setName] = useState("");
  const [category, setCategory] = useState("");
  const [domain, setDomain] = useState("");
  const [aliasesText, setAliasesText] = useState("");
  const [query, setQuery] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const skills = taxonomy?.skills ?? [];
  const categories = taxonomy?.categories ?? [];
  const domains = taxonomy?.domains ?? [];
  const needle = query.trim().toLowerCase();
  const filtered = needle
    ? skills.filter((skill) =>
        [skill.name, skill.category, skill.domain ?? "", ...(skill.aliases ?? [])]
          .join(" ")
          .toLowerCase()
          .includes(needle),
      )
    : skills;

  function resetForm() {
    setName("");
    setCategory("");
    setDomain("");
    setAliasesText("");
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    clearMessages();

    if (name.trim().length < 2) {
      onError("Skill name must contain at least 2 characters.");
      return;
    }
    if (category.trim().length < 2) {
      onError("Choose a category or type a new one.");
      return;
    }

    setSubmitting(true);
    try {
      const skill = await api.createSkill({
        name: name.trim(),
        category: category.trim(),
        domain: domain.trim() || undefined,
        aliases: splitList(aliasesText),
      });
      onCreated(skill);
      onNotice(
        `Skill added: ${skill.name} (${skill.category}). You can now use it in job roles, courses, and employee profiles.`,
      );
      resetForm();
      setShowForm(false);
    } catch (err) {
      onError(getErrorMessage(err));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <>
      <div className="panel-head">
        <div>
          <p className="eyebrow">Skill taxonomy</p>
          <h2>Skills</h2>
        </div>
        <button
          type="button"
          className="btn btn-primary btn-small"
          onClick={() => {
            clearMessages();
            setShowForm((value) => !value);
          }}
        >
          <IconPlus size={16} />
          {showForm ? "Close form" : "Add skill"}
        </button>
      </div>

      {showForm && (
        <form className="card catalog-form" onSubmit={handleSubmit}>
          <div className="form-grid">
            <label className="field">
              <span>Skill name</span>
              <input
                type="text"
                value={name}
                onChange={(event) => setName(event.target.value)}
                placeholder="Content Strategy"
                minLength={2}
                maxLength={80}
                required
              />
            </label>

            <label className="field">
              <span>Category</span>
              <input
                type="text"
                value={category}
                onChange={(event) => setCategory(event.target.value)}
                placeholder="Marketing"
                list="skill-category-options"
                minLength={2}
                maxLength={80}
                required
              />
              <datalist id="skill-category-options">
                {categories.map((item) => (
                  <option key={item} value={item} />
                ))}
              </datalist>
            </label>

            <label className="field">
              <span>Domain</span>
              <input
                type="text"
                value={domain}
                onChange={(event) => setDomain(event.target.value)}
                placeholder="Marketing"
                list="skill-domain-options"
                maxLength={80}
              />
              <datalist id="skill-domain-options">
                {domains.map((item) => (
                  <option key={item} value={item} />
                ))}
              </datalist>
            </label>

            <label className="field">
              <span>Aliases</span>
              <input
                type="text"
                value={aliasesText}
                onChange={(event) => setAliasesText(event.target.value)}
                placeholder="Content planning; Content approach"
              />
            </label>
          </div>

          <p className="field-hint">
            Pick an existing category or type a new one (for example Marketing). Domain is optional;
            it defaults to the matching domain or the category name. Separate aliases with commas.
          </p>

          <div className="form-actions">
            <button
              type="button"
              className="btn btn-ghost btn-small"
              onClick={() => {
                resetForm();
                setShowForm(false);
                clearMessages();
              }}
            >
              Cancel
            </button>
            <button type="submit" className="btn btn-primary btn-small" disabled={submitting}>
              {submitting ? (
                <>
                  <Spinner size={15} />
                  Saving…
                </>
              ) : (
                "Save skill"
              )}
            </button>
          </div>
        </form>
      )}

      {loading ? (
        <PanelSkeleton rows={6} />
      ) : skills.length === 0 ? (
        <EmptyState title="No skills" hint="Add a skill so roles and courses can reference it." />
      ) : (
        <>
          <label className="field catalog-search">
            <span>Search skills</span>
            <input
              type="search"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="Search by name, category, or domain"
            />
          </label>

          {filtered.length === 0 ? (
            <EmptyState title="No matching skills" hint="Try another search term." />
          ) : (
            <div className="card table-card">
              <div className="table-scroll">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th scope="col">Skill</th>
                      <th scope="col">Category</th>
                      <th scope="col">Domain</th>
                      <th scope="col">Aliases</th>
                      <th scope="col">Source</th>
                    </tr>
                  </thead>
                  <tbody>
                    {filtered.map((skill) => (
                      <tr key={skill.id}>
                        <td>
                          <span className="cell-title">{skill.name}</span>
                          <span className="cell-sub">{skill.id}</span>
                        </td>
                        <td>{skill.category}</td>
                        <td>{skill.domain || "—"}</td>
                        <td>{(skill.aliases ?? []).length > 0 ? (skill.aliases ?? []).join(", ") : "—"}</td>
                        <td>
                          <span className={`badge ${skill.is_custom ? "badge-amber" : "badge-neutral"}`}>
                            {skill.is_custom ? "Custom" : "Core"}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </>
      )}
    </>
  );
}

// ---------------------------------------------------------------------------
// Courses
// ---------------------------------------------------------------------------
interface CoursesPanelProps extends MessageProps {
  courses: Course[];
  loading: boolean;
  onCreated: (course: Course) => void;
}

function CoursesPanel({ courses, loading, onCreated, onError, onNotice, clearMessages }: CoursesPanelProps) {
  const [showForm, setShowForm] = useState(false);
  const [title, setTitle] = useState("");
  const [provider, setProvider] = useState("");
  const [level, setLevel] = useState("Intermediate");
  const [duration, setDuration] = useState("");
  const [rating, setRating] = useState("4.5");
  const [targetText, setTargetText] = useState("");
  const [tagsText, setTagsText] = useState("");
  const [keywordsText, setKeywordsText] = useState("");
  const [description, setDescription] = useState("");
  const [submitting, setSubmitting] = useState(false);

  function resetForm() {
    setTitle("");
    setProvider("");
    setLevel("Intermediate");
    setDuration("");
    setRating("4.5");
    setTargetText("");
    setTagsText("");
    setKeywordsText("");
    setDescription("");
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    clearMessages();

    const targets = splitList(targetText);
    if (targets.length === 0) {
      onError("Add at least one target skill.");
      return;
    }
    const durationNumber = Number(duration);
    if (!Number.isFinite(durationNumber) || durationNumber <= 0) {
      onError("Duration must be a positive number of hours.");
      return;
    }
    const ratingNumber = Number(rating);
    if (!Number.isFinite(ratingNumber) || ratingNumber < 0 || ratingNumber > 5) {
      onError("Rating must be from 0 to 5.");
      return;
    }

    setSubmitting(true);
    try {
      const course = await api.createCourse({
        title: title.trim(),
        provider: provider.trim(),
        level,
        duration_hours: durationNumber,
        target_skills: targets,
        skill_tags: splitList(tagsText),
        syllabus_keywords: splitList(keywordsText),
        description: description.trim(),
        rating: ratingNumber,
      });
      onCreated(course);
      onNotice(`Course added: ${course.title}`);
      resetForm();
      setShowForm(false);
    } catch (err) {
      onError(getErrorMessage(err));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <>
      <div className="panel-head">
        <div>
          <p className="eyebrow">Learning catalog</p>
          <h2>Courses</h2>
        </div>
        <button
          type="button"
          className="btn btn-primary btn-small"
          onClick={() => {
            clearMessages();
            setShowForm((value) => !value);
          }}
        >
          <IconPlus size={16} />
          {showForm ? "Close form" : "Add course"}
        </button>
      </div>

      {showForm && (
        <form className="card catalog-form" onSubmit={handleSubmit}>
          <div className="form-grid">
            <label className="field span-2">
              <span>Course title</span>
              <input
                type="text"
                value={title}
                onChange={(event) => setTitle(event.target.value)}
                placeholder="Kubernetes for Platform Teams"
                minLength={2}
                maxLength={200}
                required
              />
            </label>

            <label className="field">
              <span>Provider</span>
              <input
                type="text"
                value={provider}
                onChange={(event) => setProvider(event.target.value)}
                placeholder="Coursera"
                maxLength={120}
                required
              />
            </label>

            <label className="field">
              <span>Level</span>
              <select value={level} onChange={(event) => setLevel(event.target.value)}>
                <option value="Beginner">Beginner</option>
                <option value="Intermediate">Intermediate</option>
                <option value="Advanced">Advanced</option>
              </select>
            </label>

            <label className="field">
              <span>Duration (hours)</span>
              <input
                type="number"
                value={duration}
                onChange={(event) => setDuration(event.target.value)}
                min={0.5}
                max={500}
                step={0.5}
                placeholder="12"
                required
              />
            </label>

            <label className="field">
              <span>Rating (0–5)</span>
              <input
                type="number"
                value={rating}
                onChange={(event) => setRating(event.target.value)}
                min={0}
                max={5}
                step={0.1}
                required
              />
            </label>

            <label className="field span-2">
              <span>Target skills</span>
              <textarea
                className="code-input"
                value={targetText}
                onChange={(event) => setTargetText(event.target.value)}
                rows={2}
                spellCheck={false}
                placeholder="Docker; Kubernetes; CI/CD"
                required
              />
            </label>

            <label className="field">
              <span>Skill tags</span>
              <input
                type="text"
                value={tagsText}
                onChange={(event) => setTagsText(event.target.value)}
                placeholder="docker; kubernetes; devops"
              />
            </label>

            <label className="field">
              <span>Syllabus keywords</span>
              <input
                type="text"
                value={keywordsText}
                onChange={(event) => setKeywordsText(event.target.value)}
                placeholder="pods; deployments; helm"
              />
            </label>

            <label className="field span-2">
              <span>Description</span>
              <input
                type="text"
                value={description}
                onChange={(event) => setDescription(event.target.value)}
                placeholder="One-line course focus"
                maxLength={600}
              />
            </label>
          </div>

          <div className="form-actions">
            <button
              type="button"
              className="btn btn-ghost btn-small"
              onClick={() => {
                resetForm();
                setShowForm(false);
                clearMessages();
              }}
            >
              Cancel
            </button>
            <button type="submit" className="btn btn-primary btn-small" disabled={submitting}>
              {submitting ? (
                <>
                  <Spinner size={15} />
                  Saving…
                </>
              ) : (
                "Save course"
              )}
            </button>
          </div>
        </form>
      )}

      {loading ? (
        <PanelSkeleton rows={6} />
      ) : courses.length === 0 ? (
        <EmptyState title="No courses" hint="Add a course so recommendations have something to rank." />
      ) : (
        <div className="card table-card">
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th scope="col">Course</th>
                  <th scope="col">Provider</th>
                  <th scope="col">Level</th>
                  <th scope="col">Hours</th>
                  <th scope="col">Target skills</th>
                  <th scope="col">Rating</th>
                </tr>
              </thead>
              <tbody>
                {courses.map((course) => (
                  <tr key={course.id}>
                    <td>
                      <span className="cell-title">{course.title}</span>
                      <span className="cell-sub">{course.code}</span>
                    </td>
                    <td>{course.provider}</td>
                    <td>
                      <span className={`badge ${levelBadge(course.level)}`}>{course.level}</span>
                    </td>
                    <td className="num nowrap">{course.duration_hours}h</td>
                    <td>
                      <div className="table-pills">
                        {course.target_skills.map((skill) => (
                          <span className="skill-pill skill-pill-soft" key={skill}>
                            {skill}
                          </span>
                        ))}
                      </div>
                    </td>
                    <td className="num nowrap rating-cell">★ {course.rating.toFixed(1)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </>
  );
}

// ---------------------------------------------------------------------------
// Import
// ---------------------------------------------------------------------------
interface ImportPanelProps extends MessageProps {
  onImported: () => Promise<void> | void;
}

function ImportErrorList({ errors }: { errors: ImportErrorItem[] }) {
  if (errors.length === 0) return null;
  return (
    <ul className="error-list">
      {errors.map((error, index) => (
        <li key={`${error.row}-${error.field ?? "row"}-${index}`}>
          <strong>Row {error.row}</strong>
          {error.field ? (
            <>
              {" · "}
              <code>{error.field}</code>
            </>
          ) : null}
          {" — "}
          {error.message}
        </li>
      ))}
    </ul>
  );
}

function ImportPanel({ onImported, onError, onNotice, clearMessages }: ImportPanelProps) {
  const [datasetType, setDatasetType] = useState("employees");
  const [file, setFile] = useState<File | null>(null);
  const [upsert, setUpsert] = useState(true);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<ImportResult | null>(null);
  const [importErrors, setImportErrors] = useState<ImportErrorItem[]>([]);
  const [fileInputKey, setFileInputKey] = useState(0);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    clearMessages();
    setResult(null);
    setImportErrors([]);

    if (!file) {
      onError("Choose a CSV or JSON file first.");
      return;
    }

    setBusy(true);
    try {
      const response = await api.importDataset(datasetType, file, upsert);
      setResult(response);
      setImportErrors(response.errors);
      onNotice(response.message);
      await onImported();
      setFile(null);
      setFileInputKey((key) => key + 1);
    } catch (err) {
      onError(getErrorMessage(err));
      setImportErrors(extractImportErrors(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <div className="panel-head">
        <div>
          <p className="eyebrow">Dataset tools</p>
          <h2>Import data</h2>
        </div>
        <span className="badge badge-neutral">CSV · JSON</span>
      </div>

      <div className="import-grid">
        <form className="card import-card" onSubmit={handleSubmit}>
          <div className="form-stack">
            <label className="field">
              <span>Dataset type</span>
              <select
                value={datasetType}
                onChange={(event) => {
                  setDatasetType(event.target.value);
                  clearMessages();
                  setResult(null);
                  setImportErrors([]);
                }}
              >
                <option value="employees">Employees</option>
                <option value="job_roles">Job roles</option>
                <option value="courses">Courses</option>
              </select>
            </label>

            <label className="field">
              <span>Data file</span>
              <span className="file-drop">
                <input
                  key={fileInputKey}
                  type="file"
                  accept=".csv,.json,text/csv,application/json"
                  onChange={(event) => {
                    setFile(event.target.files?.[0] ?? null);
                    clearMessages();
                    setResult(null);
                    setImportErrors([]);
                  }}
                />
                <small>{file ? file.name : "Choose a .csv or .json file"}</small>
              </span>
            </label>

            <label className="check-row">
              <input
                type="checkbox"
                checked={upsert}
                onChange={(event) => setUpsert(event.target.checked)}
              />
              Update matching records on duplicate keys
            </label>

            <button className="btn btn-primary" type="submit" disabled={busy || !file}>
              {busy ? (
                <>
                  <Spinner size={16} />
                  Importing…
                </>
              ) : (
                <>
                  <IconUpload size={16} />
                  Import file
                </>
              )}
            </button>

            <p className="field-hint">
              CSV headers must match the sample files. Files are limited to 2 MB.
            </p>
          </div>
        </form>

        <section className="card import-card">
          <p className="eyebrow">Validation report</p>
          <h2>Import summary</h2>

          {result ? (
            <>
              <div className="result-grid">
                <div className="result-tile">
                  <strong>{result.rows_total}</strong>
                  <span>Rows read</span>
                </div>
                <div className="result-tile result-ok">
                  <strong>{result.created}</strong>
                  <span>Created</span>
                </div>
                <div className="result-tile result-warm">
                  <strong>{result.updated}</strong>
                  <span>Updated</span>
                </div>
                <div className="result-tile">
                  <strong>{result.skipped}</strong>
                  <span>Skipped</span>
                </div>
              </div>

              {result.errors.length > 0 ? (
                <>
                  <p className="result-label">Row errors</p>
                  <ImportErrorList errors={result.errors} />
                </>
              ) : (
                <p className="muted-line result-clean">No validation errors.</p>
              )}
            </>
          ) : importErrors.length > 0 ? (
            <>
              <p className="result-label">Row errors</p>
              <ImportErrorList errors={importErrors} />
            </>
          ) : (
            <div className="import-placeholder">
              <span className="empty-mark">↑</span>
              <strong>No import yet</strong>
              <p>Upload a file to see validation results.</p>
            </div>
          )}
        </section>
      </div>
    </>
  );
}

// ---------------------------------------------------------------------------
// Evaluation
// ---------------------------------------------------------------------------
interface EvaluationPanelProps {
  onError: (message: string) => void;
  clearMessages: () => void;
}

function EvaluationPanel({ onError, clearMessages }: EvaluationPanelProps) {
  const [metrics, setMetrics] = useState<EvaluationMetrics | null>(null);
  const [loading, setLoading] = useState(true);
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    api
      .evaluationMetrics()
      .then((result) => {
        if (!cancelled) setMetrics(result);
      })
      .catch((err) => {
        if (!cancelled) onError(getErrorMessage(err));
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [reloadKey, onError]);

  if (loading) return <PanelSkeleton rows={7} />;

  if (!metrics) {
    return (
      <EmptyState
        title="Evaluation unavailable"
        hint="Clear the error above, then retry."
        action={
          <button
            type="button"
            className="btn btn-ghost btn-small"
            onClick={() => {
              clearMessages();
              setReloadKey((key) => key + 1);
            }}
          >
            Retry
          </button>
        }
      />
    );
  }

  const tiles = [
    { label: "Precision@3", value: metrics.precision_at_3.toFixed(3) },
    { label: "Precision@5", value: metrics.precision_at_5.toFixed(3) },
    { label: "Recall@3", value: metrics.recall_at_3.toFixed(3) },
    { label: "Recall@5", value: metrics.recall_at_5.toFixed(3) },
    { label: "MRR", value: metrics.mrr.toFixed(3) },
    { label: "Cases", value: String(metrics.cases_count) },
  ];

  const generated = new Date(metrics.generated_at);
  const generatedLabel = Number.isNaN(generated.getTime()) ? metrics.generated_at : generated.toLocaleString();

  return (
    <>
      <div className="panel-head">
        <div>
          <p className="eyebrow">ML evaluation</p>
          <h2>Benchmark metrics</h2>
        </div>
        <span className="badge badge-neutral">Benchmark v{metrics.benchmark_version}</span>
      </div>

      <div className="metric-grid">
        {tiles.map((tile) => (
          <div className="metric-tile" key={tile.label}>
            <span className="metric-label">{tile.label}</span>
            <strong className="metric-value">{tile.value}</strong>
          </div>
        ))}
      </div>

      <p className="eval-meta">
        Curated employee-role cases · K = {metrics.k_values.join(", ")} · Computed {generatedLabel}
      </p>

      <div className="card table-card">
        <div className="table-scroll">
          <table className="data-table eval-table">
            <thead>
              <tr>
                <th scope="col">Employee</th>
                <th scope="col">Target role</th>
                <th scope="col">Readiness</th>
                <th scope="col">P@3</th>
                <th scope="col">P@5</th>
                <th scope="col">R@5</th>
                <th scope="col">RR</th>
                <th scope="col">Courses</th>
              </tr>
            </thead>
            <tbody>
              {metrics.cases.map((item) => (
                <tr key={`${item.employee_id}-${item.target_role}`}>
                  <td>
                    <span className="cell-title">{item.employee_name}</span>
                    <span className="cell-sub">{item.employee_id}</span>
                  </td>
                  <td>
                    <span className="cell-title">{item.target_role_title}</span>
                    <span className="cell-sub">{item.target_role}</span>
                  </td>
                  <td className="num nowrap">{item.readiness_pct.toFixed(1)}%</td>
                  <td className="num">{item.precision_at_3.toFixed(3)}</td>
                  <td className="num">{item.precision_at_5.toFixed(3)}</td>
                  <td className="num">{item.recall_at_5.toFixed(3)}</td>
                  <td className="num">{item.reciprocal_rank.toFixed(3)}</td>
                  <td>
                    <span className="cell-title case-codes">
                      {item.recommended_courses.length > 0
                        ? item.recommended_courses.join(" · ")
                        : "No recommendations"}
                    </span>
                    <span className="cell-sub">Expected: {item.relevant_courses.join(" · ")}</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </>
  );
}

// ---------------------------------------------------------------------------
// Catalog page shell
// ---------------------------------------------------------------------------
export default function CatalogPage() {
  const [tab, setTab] = useState<CatalogTab>("roles");
  const [roles, setRoles] = useState<JobRole[]>([]);
  const [courses, setCourses] = useState<Course[]>([]);
  const [taxonomy, setTaxonomy] = useState<SkillTaxonomy | null>(null);
  const [loadingCatalog, setLoadingCatalog] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    let cancelled = false;
    Promise.all([api.listRoles(), api.listCourses(), api.getSkillTaxonomy()])
      .then(([roleList, courseList, skillTaxonomy]) => {
        if (cancelled) return;
        setRoles(roleList);
        setCourses(courseList);
        setTaxonomy(skillTaxonomy);
      })
      .catch((err) => {
        if (!cancelled) setError(getErrorMessage(err));
      })
      .finally(() => {
        if (!cancelled) setLoadingCatalog(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  function clearMessages() {
    setError("");
    setNotice("");
  }

  function changeTab(next: CatalogTab) {
    setTab(next);
    clearMessages();
  }

  async function refreshCatalog() {
    try {
      const [roleList, courseList, skillTaxonomy] = await Promise.all([
        api.listRoles(),
        api.listCourses(),
        api.getSkillTaxonomy(),
      ]);
      setRoles(roleList);
      setCourses(courseList);
      setTaxonomy(skillTaxonomy);
    } catch (err) {
      setError(getErrorMessage(err));
    }
  }

  function addSkillToTaxonomy(skill: TaxonomySkill) {
    setTaxonomy((prev) => {
      const base: SkillTaxonomy = prev ?? { categories: [], domains: [], skills: [] };
      const categories = base.categories.includes(skill.category)
        ? base.categories
        : [...base.categories, skill.category];
      const existingDomains = base.domains ?? [];
      const domains =
        skill.domain && !existingDomains.includes(skill.domain)
          ? [...existingDomains, skill.domain]
          : existingDomains;
      return { ...base, categories, domains, skills: [...base.skills, skill] };
    });
  }

  const tabs: { id: CatalogTab; label: string; count?: number }[] = [
    { id: "roles", label: "Job roles", count: roles.length },
    { id: "skills", label: "Skills", count: taxonomy?.skills.length },
    { id: "courses", label: "Courses", count: courses.length },
    { id: "import", label: "Import" },
    { id: "evaluation", label: "Evaluation" },
  ];

  const shared: MessageProps = {
    onError: setError,
    onNotice: setNotice,
    clearMessages,
  };

  return (
    <div>
      <div className="page-head">
        <div>
          <p className="eyebrow">HR workspace</p>
          <h1>Catalog &amp; datasets</h1>
        </div>
        <span className="status-pill status-near">HR access</span>
      </div>

      <div className="tabs" role="tablist" aria-label="Catalog sections">
        {tabs.map((item) => (
          <button
            key={item.id}
            type="button"
            role="tab"
            aria-selected={tab === item.id}
            className={`tab-btn ${tab === item.id ? "active" : ""}`}
            onClick={() => changeTab(item.id)}
          >
            {item.label}
            {item.count !== undefined && <span className="tab-count">{item.count}</span>}
          </button>
        ))}
      </div>

      <ErrorBanner message={error} onDismiss={() => setError("")} />
      <SuccessBanner message={notice} onDismiss={() => setNotice("")} />

      {tab === "roles" && (
        <RolesPanel
          roles={roles}
          loading={loadingCatalog}
          onCreated={(role) => setRoles((prev) => [...prev, role])}
          {...shared}
        />
      )}

      {tab === "skills" && (
        <SkillsPanel
          taxonomy={taxonomy}
          loading={loadingCatalog}
          onCreated={addSkillToTaxonomy}
          {...shared}
        />
      )}

      {tab === "courses" && (
        <CoursesPanel
          courses={courses}
          loading={loadingCatalog}
          onCreated={(course) => setCourses((prev) => [...prev, course])}
          {...shared}
        />
      )}

      {tab === "import" && <ImportPanel onImported={refreshCatalog} {...shared} />}

      {tab === "evaluation" && (
        <EvaluationPanel onError={setError} clearMessages={clearMessages} />
      )}
    </div>
  );
}
