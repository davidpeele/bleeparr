export const activityDefaults = { search: '', status: '', action: '', hideCompleted: false, hideIgnored: false };
export const actionLabels = { retry: 'Retry', review:'Review muting', search: 'Search releases', match: 'Check release match', replace: 'Blocklist & search', ignore: 'Ignore' };
export const subtitleReplaceable = ['subtitle_missing','invalid_subtitles','subtitle_language_mismatch','subtitle_language_uncertain','subtitle_coverage_suspect','subtitle_alignment_review'];
export function jobActions(job, blocklistEnabled, subtitleReplaceEnabled = false) {
  const actions = [];
  if (['failed', 'retry', 'blocked', 'no_matches','review','ignored'].includes(job.status)) actions.push('retry');
  if (job.status==='review' && job.result?.error_code==='muting_review') actions.push('review');
  if (job.status === 'failed' && job.result?.error_code === 'invalid_media') {
    actions.push('search', 'match');
    if (blocklistEnabled) actions.push('replace');
  }
  // Subtitle failures on Sonarr/Radarr files can be fixed by a different release.
  if (['failed','review'].includes(job.status) && subtitleReplaceable.includes(job.result?.error_code) && job.kind && job.item_id > 0) {
    actions.push('match');
    if (subtitleReplaceEnabled) actions.push('replace');
  }
  if (['failed','blocked','review','no_matches'].includes(job.status)) actions.push('ignore');
  return actions;
}
export function filterActivity(jobs, filters, blocklistEnabled, subtitleReplaceEnabled = false) {
  // Choosing "Completed" as the status shows them even when they are hidden.
  return jobs.filter(job => (!filters.status || job.status === filters.status)
    && !(filters.hideCompleted && !filters.status && job.status === 'completed')
    && !(filters.hideIgnored && !filters.status && job.status === 'ignored')
    && (!filters.action || jobActions(job, blocklistEnabled, subtitleReplaceEnabled).includes(filters.action))
    && job.title.toLowerCase().includes(filters.search.trim().toLowerCase()));
}

// Keep attempt history while distinguishing failures superseded by a successful job.
export function resolveActivity(jobs) {
  const completed = new Map();
  const key = job => job.item_id > 0 && ['sonarr', 'radarr'].includes(job.kind)
    ? `${job.kind}:${job.item_id}` : null;
  for (const job of jobs) {
    const identity = key(job);
    if (identity && job.status === 'completed' && job.id > (completed.get(identity) || 0)) completed.set(identity, job.id);
  }
  return jobs.map(job => {
    const completion = completed.get(key(job));
    if (!['failed', 'blocked', 'review'].includes(job.status) || !completion || completion <= job.id) return job;
    return {...job, status: 'resolved', original_status: job.status, resolved_by: completion};
  });
}
