export const activityDefaults = { search: '', status: '', action: '' };
export const actionLabels = { retry: 'Retry', review:'Review muting', search: 'Search releases', match: 'Check release match', replace: 'Blocklist & search' };
export const subtitleReplaceable = ['subtitle_missing','invalid_subtitles','subtitle_language_mismatch','subtitle_language_uncertain','subtitle_coverage_suspect','subtitle_alignment_review'];
export function jobActions(job, blocklistEnabled, subtitleReplaceEnabled = false) {
  const actions = [];
  if (['failed', 'retry', 'blocked', 'no_matches','review'].includes(job.status)) actions.push('retry');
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
  return actions;
}
export function filterActivity(jobs, filters, blocklistEnabled, subtitleReplaceEnabled = false) {
  return jobs.filter(job => (!filters.status || job.status === filters.status)
    && (!filters.action || jobActions(job, blocklistEnabled, subtitleReplaceEnabled).includes(filters.action))
    && job.title.toLowerCase().includes(filters.search.trim().toLowerCase()));
}
