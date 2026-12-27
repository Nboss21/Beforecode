/** TEMPORARY: follows the example in the Backend Specification. Replace with OpenAPI types. */
export interface Match {
  id: string;
  project: { id: string; title: string };
  score: number;
  high_overlap: boolean;
  fields?: { title?: number; problem?: number; objectives?: number };
  pairs?: { yours: string; theirs: string; score: number }[];
  statement: string | null;
}
export interface Assessment {
  status: 'queued' | 'running' | 'done' | 'failed';
  matches?: Match[];
  hidden?: { count: number; band: 'high' | 'medium' | 'low' };
}
