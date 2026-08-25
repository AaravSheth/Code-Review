/**
 * Unified-diff parser.
 *
 * Restricting reports to changed lines is what keeps a PR comment actionable. A
 * bot that flags pre-existing issues elsewhere in the file gives the author work
 * they did not create, and they start ignoring it. So the whole changed file is
 * *read* for context, but only added lines are *reportable*.
 *
 * Deleted lines are deliberately not reportable: a removed secret is still
 * exposed in history, but that is a history-scanning concern, not a diff one.
 *
 * The parser is defensive by necessity. A diff comes from a stranger's pull
 * request, so malformed hunk headers, absurd line counts and path-traversal
 * filenames are expected inputs rather than exceptional ones.
 */

import type { ChangedFile } from '@/lib/types';

const HUNK = /^@@+ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@/;

const MAX_FILES = 400;
const MAX_LINES_PER_FILE = 20_000;

/** Extensions we never analyse: generated, vendored, or binary. */
const SKIP_PATH =
  /(?:^|\/)(?:node_modules|vendor|dist|build|out|\.next|coverage|__pycache__|\.venv)\/|\.(?:min\.js|min\.css|map|lock|png|jpe?g|gif|webp|svg|ico|pdf|zip|gz|tar|woff2?|ttf|eot|mp[34]|mov|wasm)$|(?:package-lock\.json|yarn\.lock|pnpm-lock\.yaml|poetry\.lock|Cargo\.lock|go\.sum)$/i;

function cleanPath(raw: string): string | null {
  let p = raw.trim();
  if (!p || p === '/dev/null') return null;
  if (p.startsWith('a/') || p.startsWith('b/')) p = p.slice(2);
  if (p.length >= 2 && p.startsWith('"') && p.endsWith('"')) p = p.slice(1, -1);
  p = p.split('\t')[0]!.trim();
  // Reject anything that escapes the repository root.
  if (!p || p.startsWith('/') || p.split('/').includes('..')) return null;
  return p;
}

function blank(path: string): ChangedFile {
  return {
    path,
    previousPath: null,
    addedLines: new Set<number>(),
    removedCount: 0,
    isNew: false,
    isDeleted: false,
    isBinary: false,
    isRenamed: false,
    newContent: new Map<number, string>(),
  };
}

export function parseUnifiedDiff(diff: string): ChangedFile[] {
  const files: ChangedFile[] = [];
  let current: ChangedFile | null = null;
  let newLine = 0;

  for (const line of diff.split('\n')) {
    if (line.startsWith('diff --git')) {
      if (files.length >= MAX_FILES) break;
      current = null;
      newLine = 0;
      const parts = line.split(' b/');
      if (parts.length >= 2) {
        const path = cleanPath(`b/${parts.slice(1).join(' b/')}`);
        if (path) {
          current = blank(path);
          files.push(current);
        }
      }
      continue;
    }

    if (!current) {
      // Tolerate a bare diff with no `diff --git` header.
      if (line.startsWith('+++ ')) {
        const path = cleanPath(line.slice(4));
        if (path) {
          current = blank(path);
          files.push(current);
        }
      }
      continue;
    }

    if (line.startsWith('new file mode')) { current.isNew = true; continue; }
    if (line.startsWith('deleted file mode')) { current.isDeleted = true; continue; }
    if (line.startsWith('rename from ')) {
      current.previousPath = cleanPath(line.slice(12));
      current.isRenamed = true;
      continue;
    }
    if (line.startsWith('Binary files') || line.startsWith('GIT binary patch')) {
      current.isBinary = true;
      continue;
    }
    if (line.startsWith('+++ ')) {
      const path = cleanPath(line.slice(4));
      if (path) current.path = path;
      continue;
    }
    if (line.startsWith('--- ') || line.startsWith('index ')) continue;

    const hunk = HUNK.exec(line);
    if (hunk) {
      newLine = Number.parseInt(hunk[3]!, 10);
      continue;
    }

    if (line === '') { newLine += 1; continue; }

    const marker = line[0];
    const body = line.slice(1);

    if (marker === '+') {
      if (current.addedLines.size < MAX_LINES_PER_FILE) {
        current.addedLines.add(newLine);
        current.newContent.set(newLine, body);
      }
      newLine += 1;
    } else if (marker === '-') {
      current.removedCount += 1;
    } else if (marker === ' ') {
      // Context lines are kept: analysers need surrounding code to judge a
      // construct, even though a hit on them is not reportable.
      current.newContent.set(newLine, body);
      newLine += 1;
    }
    // '\' is "No newline at end of file"; anything else is ignored rather than
    // trusted, so the line counter cannot drift and mislocate a finding.
  }

  return files.filter((f) => !SKIP_PATH.test(f.path));
}

/** Files worth spending analysis on. */
export function analysable(files: ChangedFile[]): ChangedFile[] {
  return files.filter((f) => !f.isDeleted && !f.isBinary && f.addedLines.size > 0);
}

/** Reconstruct the visible portion of the new file, in line order. */
export function contentLines(file: ChangedFile): Array<[number, string]> {
  return [...file.newContent.entries()].sort((a, b) => a[0] - b[0]);
}

/** The new file as text, for whole-file regex checks. */
export function contentText(file: ChangedFile): string {
  return contentLines(file).map(([, text]) => text).join('\n');
}

export function languageOf(path: string): string {
  const name = path.split('/').pop()?.toLowerCase() ?? '';
  const byName: Record<string, string> = {
    dockerfile: 'dockerfile',
    makefile: 'makefile',
    '.env': 'dotenv',
    'requirements.txt': 'requirements',
  };
  if (byName[name]) return byName[name]!;
  const ext = name.includes('.') ? name.split('.').pop()! : '';
  const byExt: Record<string, string> = {
    py: 'python', pyi: 'python',
    ts: 'typescript', tsx: 'typescript', mts: 'typescript', cts: 'typescript',
    js: 'javascript', jsx: 'javascript', mjs: 'javascript', cjs: 'javascript',
    sql: 'sql', sh: 'shell', bash: 'shell', zsh: 'shell',
    yml: 'yaml', yaml: 'yaml', json: 'json', toml: 'toml',
    ini: 'ini', cfg: 'ini', conf: 'ini', env: 'dotenv',
    md: 'markdown', mdx: 'markdown', rst: 'markdown', txt: 'text',
    go: 'go', rs: 'rust', java: 'java', kt: 'kotlin', rb: 'ruby',
    php: 'php', cs: 'csharp', swift: 'swift', c: 'c', h: 'c',
    cpp: 'cpp', hpp: 'cpp', tf: 'terraform', tfvars: 'terraform',
    html: 'html', vue: 'vue', svelte: 'svelte', css: 'css', scss: 'css',
  };
  return byExt[ext] ?? 'unknown';
}
