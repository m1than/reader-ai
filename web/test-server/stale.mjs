// WEB-UI INV-UI-4 "Fresh builds": the [browser] tests run against the builds they test. A build is stale when it is
// older than the newest input: the app and story sources, WEB-DIAGRAM's build plugin and harness (web/patch), the
// vendored library, the entry HTML, the package manifest, the lockfile and the Vite config. `.DS_Store` files are
// ignored (Finder writes them without changing a build), and so are build outputs inside an input directory
// (web/patch/harness/dist is the harness build itself).
// Live run 2026-11-24: a Storybook build from before the design pass failed two render.spec checks with no product
// fault.
import { readdirSync, statSync } from 'node:fs';
import { join, relative, sep } from 'node:path';

export const INPUT_DIRS = ['src', '.storybook', 'vendor', 'patch'];
export const INPUT_FILES = ['index.html', 'package.json', 'package-lock.json', 'vite.config.ts'];
export const BUILDS = ['dist/index.html', 'storybook-static/index.json', 'patch/harness/dist/index.html'];
/** Build output inside an input directory (the harness build), relative to the web root: not an input. */
export const IGNORED_DIRS = ['patch/harness/dist'];

const mtime = (path) => {
  try {
    return statSync(path).mtimeMs;
  } catch {
    return null;
  }
};

const newestIn = (webRoot, dir) => {
  let entries;
  try {
    entries = readdirSync(join(webRoot, dir), { recursive: true, withFileTypes: true });
  } catch {
    return 0;
  }
  const ignored = (path) => {
    const rel = relative(webRoot, path).split(sep).join('/');
    return IGNORED_DIRS.some((d) => rel === d || rel.startsWith(`${d}/`));
  };
  return entries
    .filter((d) => d.isFile() && d.name !== '.DS_Store' && !ignored(d.parentPath))
    .reduce((m, d) => Math.max(m, mtime(join(d.parentPath, d.name)) ?? 0), 0);
};

/** The builds under `webRoot` that are missing or older than the newest input. */
export const staleBuilds = (webRoot) => {
  const inputs = Math.max(
    ...INPUT_DIRS.map((d) => newestIn(webRoot, d)),
    ...INPUT_FILES.map((f) => mtime(join(webRoot, f)) ?? 0),
  );
  return BUILDS.filter((b) => (mtime(join(webRoot, b)) ?? -1) < inputs);
};
