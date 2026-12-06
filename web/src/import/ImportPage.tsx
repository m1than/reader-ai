// The /import page (WEB-UI FR-UI-12, FR-UI-13 mount note): WEB-PLAN's page unchanged (its one h1 "Import a source"
// and "Your sources"), then WEB-IMPORT's upload sections, then SRV-GOAL's one goal panel (FR-IMPORT-3's goal
// paragraph; WEB-PLAN FR-IMPORT-6's attach). When an upload is ready, "Your sources" is refreshed so the new source
// offers "Plan study time".
import { useQueryClient } from '@tanstack/react-query';
import { useCallback, useMemo, useRef, useState } from 'react';
import { useServices } from '../app/context';
import { codeOf, useGoalApi, useLanguage } from '../goal/hooks';
import { IntakePanel, type GoalKey } from '../goal/IntakePanel';
import { YourSources } from '../manage/YourSources';
import { createUploadApi } from './api';
import { ImportPage as PlanImportPage } from './plan/ImportPage';
import { UploadSections, type MaterialInfo } from './UploadSections';

const TITLE_CHARS = 200;

/** FR-IMPORT-3: the file name without `.pdf`, controls as spaces, trimmed, cut to 200 code points; else the id. */
export const courseTitle = (filename: string, materialId: string): string => {
  // eslint-disable-next-line no-control-regex
  const cleaned = filename.replace(/\.pdf$/i, '').replace(/[\u0000-\u001f\u007f]/g, ' ').trim();
  const cut = [...cleaned].slice(0, TITLE_CHARS).join('').trim();
  return cut === '' ? materialId : cut;
};

interface GoalHost {
  key: GoalKey;
  language: 'ru' | 'en';
  resumable: boolean;
}

export function ImportPage() {
  // NFR-UI-1: the upload client is built here, in this lazy chunk, from the shell's fetch and 401 hook.
  const { upload: given, http } = useServices();
  const upload = useMemo(() => given ?? (http ? createUploadApi(http) : undefined), [given, http]);
  const client = useQueryClient();
  const goalApi = useGoalApi();
  const interfaceLanguage = useLanguage();
  const [goal, setGoal] = useState<GoalHost | null>(null);
  const [problem, setProblem] = useState<{ kind: 'network' | 'draft_exists'; material: string; course: string } | null>(null);
  const started = useRef(false);
  const goalRef = useRef<GoalHost | null>(null);
  goalRef.current = goal;

  // FR-IMPORT-3: key the one panel by the upload's material; a started panel is never re-keyed.
  const onMaterial = useCallback(
    (materialId: string, info: MaterialInfo | null) => {
      const current = goalRef.current;
      if (info) {
        if (current && (started.current || current.key.material_id === materialId)) return;
        setGoal({
          key: { material_id: materialId, course_title: courseTitle(info.filename, materialId) },
          language: info.language === 'ru' || info.language === 'en' ? info.language : interfaceLanguage,
          resumable: false,
        });
        return;
      }
      if (current && !started.current && current.key.material_id === materialId && !current.key.course_id) setGoal(null);
    },
    [interfaceLanguage],
  );

  // WEB-PLAN FR-IMPORT-6: attach after "Create the course"; the course id joins the panel only once attach answered.
  const attach = useCallback(
    (materialId: string, courseId: string) => {
      setProblem(null);
      goalApi
        .attach(materialId, courseId)
        .then((r) => {
          setGoal((g) =>
            g && g.key.material_id === materialId ? { ...g, key: { ...g.key, course_id: courseId }, resumable: g.resumable || r.attached } : g,
          );
        })
        .catch((e: unknown) => {
          const code = codeOf(e);
          setProblem({ kind: code === 'draft_exists' ? 'draft_exists' : 'network', material: materialId, course: courseId });
        });
    },
    [goalApi],
  );

  const onCourseCreated = useCallback(
    (materialId: string, courseId: string): boolean => {
      const current = goalRef.current;
      let hosted = false;
      if (!current) {
        setGoal({ key: { material_id: materialId, course_id: courseId }, language: interfaceLanguage, resumable: false });
        hosted = true;
      } else if (current.key.material_id === materialId) hosted = true;
      attach(materialId, courseId);
      return hosted;
    },
    [attach, interfaceLanguage],
  );

  const shownProblem = problem && goal && goal.key.material_id === problem.material ? problem : null;
  return (
    <>
      <PlanImportPage onCourseCreated={onCourseCreated} />
      {upload ? (
        <div className="page import-page">
          <UploadSections api={upload} onReady={() => void client.invalidateQueries({ queryKey: ['plan', 'materials'] })} onMaterial={onMaterial} />
        </div>
      ) : null}
      {goal ? (
        <div className="page import-page">
          <IntakePanel
            api={goalApi}
            goalKey={goal.key}
            language={goal.language}
            resumable={goal.resumable}
            attachProblem={shownProblem?.kind ?? null}
            problemCourse={shownProblem?.course}
            onRetryAttach={shownProblem ? () => attach(shownProblem.material, shownProblem.course) : undefined}
            onStarted={() => {
              started.current = true;
            }}
          />
        </div>
      ) : null}
      {/* WEB-MANAGE FR-MANAGE-5 (paired change): rename and delete the owner's sources, below the upload sections. */}
      <YourSources />
    </>
  );
}
