/**
 * Domain types shared by the analysis engine, the API routes and the UI.
 *
 * `Finding` is the single currency of the system: every analyser and the LLM all
 * normalise into it, so the renderer, the deduplicator and the confidence scorer
 * never need to know where a finding came from.
 */

export const SEVERITIES = ['critical', 'high', 'medium', 'low', 'info'] as const;
export type Severity = (typeof SEVERITIES)[number];

export const SEVERITY_RANK: Record<Severity, number> = {
  info: 0,
  low: 1,
  medium: 2,
  high: 3,
  critical: 4,
};

export const CATEGORIES = [
  'security',
  'secret',
  'correctness',
  'reliability',
  'performance',
  'maintainability',
  'style',
  'privacy',
  'disclosure',
  'dependency',
] as const;
export type Category = (typeof CATEGORIES)[number];

export type Confidence = 'high' | 'medium' | 'low';

/** Where a finding came from. Used by the confidence model. */
export type FindingSource =
  | 'pattern'
  | 'secret'
  | 'ast'
  | 'llm'
  | 'injection'
  | 'ruff'
  | 'bandit'
  | 'semgrep';

export interface Finding {
  ruleId: string;
  title: string;
  /** Why it matters. Plain prose, no chain-of-thought. */
  message: string;
  severity: Severity;
  category: Category;
  confidence: Confidence;
  /** 0..1 numeric score from the confidence model. */
  confidenceScore: number;
  source: FindingSource;

  filePath: string | null;
  lineStart: number | null;
  lineEnd: number | null;

  /** The offending line, with secrets already redacted. Safe to render. */
  evidence: string | null;
  recommendation: string | null;
  cwe: string | null;
  references: string[];

  /** Stable SHA-256 prefix used to deduplicate across PR updates. */
  fingerprint: string;
  /** Non-reversible id grouping repeats of the same underlying secret. */
  groupHash: string | null;
  /** False when evidence validation could not confirm the location. */
  verified: boolean;
}

export interface ReviewStats {
  filesChanged: number;
  linesAdded: number;
  linesRemoved: number;
  filesAnalysed: number;
  durationMs: number;
  llmProvider: string | null;
  llmUsed: boolean;
  truncated: boolean;
}

export type ReviewState =
  | 'queued'
  | 'running'
  | 'completed'
  | 'partial'
  | 'failed'
  | 'cancelled';

export interface ReviewResult {
  state: ReviewState;
  repo: string;
  prNumber: number;
  prTitle: string;
  headSha: string;
  findings: Finding[];
  stats: ReviewStats;
  analysersRun: string[];
  analysersSkipped: Record<string, string>;
  /** Present when state is 'failed' or 'partial'. Always user-safe. */
  error: string | null;
  grade: string;
  riskScore: number;
  counts: Record<Severity, number>;
}

/** A file touched by a diff, with the lines that may be reported on. */
export interface ChangedFile {
  path: string;
  previousPath: string | null;
  addedLines: Set<number>;
  removedCount: number;
  isNew: boolean;
  isDeleted: boolean;
  isBinary: boolean;
  isRenamed: boolean;
  /** New-file content reconstructed from the diff hunks, for context. */
  newContent: Map<number, string>;
}

export function worstSeverity(findings: Finding[]): Severity | null {
  let worst: Severity | null = null;
  for (const f of findings) {
    if (worst === null || SEVERITY_RANK[f.severity] > SEVERITY_RANK[worst]) {
      worst = f.severity;
    }
  }
  return worst;
}

export function countBySeverity(findings: Finding[]): Record<Severity, number> {
  const out = { critical: 0, high: 0, medium: 0, low: 0, info: 0 };
  for (const f of findings) out[f.severity] += 1;
  return out;
}

/**
 * 0-100 risk score, weighted so a single critical dominates a pile of style nits.
 * A repository with one hardcoded AWS key is not "mostly fine".
 */
export function riskScore(findings: Finding[]): number {
  const weights: Record<Severity, number> = {
    critical: 40,
    high: 15,
    medium: 5,
    low: 1,
    info: 0,
  };
  const total = findings.reduce((sum, f) => sum + weights[f.severity], 0);
  return Math.min(100, total);
}

export function grade(score: number): string {
  if (score === 0) return 'A';
  if (score < 10) return 'B';
  if (score < 25) return 'C';
  if (score < 50) return 'D';
  return 'F';
}

export function severityColour(sev: Severity): string {
  return {
    critical: '#ff5d5d',
    high: '#ff8a5b',
    medium: '#f5c451',
    low: '#5b8cff',
    info: '#6b7689',
  }[sev];
}

export function gradeColour(g: string): string {
  return (
    { A: '#3ddc84', B: '#3ddc84', C: '#f5c451', D: '#ff8a5b', F: '#ff5d5d' }[g] ??
    '#6b7689'
  );
}
