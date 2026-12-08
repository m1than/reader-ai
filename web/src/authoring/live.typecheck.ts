// @trace FR-AUTHORING-10
// Compile-time check (WEB-AUTHORING FR-AUTHORING-10): every WAKE_KINDS entry is a registered EventKind. `npm run
// typecheck` compiles this file; it has no runtime effect and is not bundled.
import type { EventKind } from '../events/types';
import { WAKE_KINDS } from './live';

export const registered: readonly EventKind[] = WAKE_KINDS;
