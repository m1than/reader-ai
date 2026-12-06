// WEB-DIAGRAM harness cases (spec header "the harness"), declared as data: what each `?case=` mounts. The diagrams come
// from VEC-DIAGRAM-4 (lesson.json) and VEC-DIAGRAM-1 (specs.json); every case has a learner session id.
import type { Role } from '../../src/diagram/spec';

export type Mount =
  | { kind: 'diagram'; cell: string; diagram: string; role: Role; source?: 'lesson' | 'specs' }
  | { kind: 'graph' }
  | { kind: 'refused' };

export interface Case { title: string; lang: 'en' | 'ru'; mounts: Mount[] }

const cell = (cellId: string, diagram: string, role: Role): Mount => ({ kind: 'diagram', cell: cellId, diagram, role });
const spec = (name: string, role: Role): Mount => ({ kind: 'diagram', cell: `spec-${name}`, diagram: name, role, source: 'specs' });

export const CASES: Readonly<Record<string, Case>> = {
  all: {
    title: 'Every role and the graph item',
    lang: 'en',
    mounts: [
      cell('d01-cache', 'dia:synthetic-cache', 'worked'),
      cell('d01-water', 'dia:synthetic-water', 'completion'),
      cell('d01-sets', 'dia:synthetic-sets', 'draw'),
      cell('d01-max', 'dia:synthetic-max', 'none'),
      { kind: 'graph' },
    ],
  },
  worked: { title: 'Worked', lang: 'en', mounts: [cell('d01-cache', 'dia:synthetic-cache', 'worked')] },
  completion: { title: 'Completion', lang: 'ru', mounts: [cell('d01-water', 'dia:synthetic-water', 'completion')] },
  draw: { title: 'Draw', lang: 'en', mounts: [cell('d01-sets', 'dia:synthetic-sets', 'draw')] },
  none: { title: 'None', lang: 'ru', mounts: [cell('d01-max', 'dia:synthetic-max', 'none')] },
  graph: { title: 'Graph item', lang: 'en', mounts: [{ kind: 'graph' }] },
  'labels-en': { title: 'English labels', lang: 'en', mounts: [spec('draw-en', 'worked')] },
  'labels-ru': { title: 'Russian labels', lang: 'ru', mounts: [spec('completion-ru', 'worked')] },
  symbols: { title: 'Symbols', lang: 'en', mounts: [spec('symbols', 'worked')] },
  max: { title: 'Twelve nodes', lang: 'ru', mounts: [spec('max-ru', 'worked')] },
  refused: { title: 'A spec validate refuses', lang: 'en', mounts: [{ kind: 'refused' }] },
};
