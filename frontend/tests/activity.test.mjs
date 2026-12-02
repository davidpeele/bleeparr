import { test } from 'node:test';
import assert from 'node:assert/strict';
import { activityDefaults, filterActivity, jobActions, resolveActivity } from '../src/activityFilters.js';
const jobs=[{id:1,title:'Silo',status:'failed',result:{error_code:'invalid_media'}},{id:2,title:'The Studio',status:'blocked',result:{error_code:'output_unwritable'}},{id:3,title:'Silo',status:'completed',result:{}},{id:4,title:'Other',status:'retry',result:{}},{id:5,title:'Running',status:'running',result:{error_code:'invalid_media'}}];
test('filters combine status, action and case-insensitive title without changing order',()=>{
 assert.deepEqual(filterActivity(jobs,{search:' SILO ',status:'failed',action:'search'},true).map(j=>j.id),[1]);
 assert.deepEqual(filterActivity(jobs,{...activityDefaults,action:'retry'},true).map(j=>j.id),[1,2,4]);
 assert.equal(filterActivity(jobs,{...activityDefaults,status:'completed',action:'retry'},true).length,0);
 assert.equal(filterActivity(jobs,activityDefaults,false).length,5);
});
test('actions match job status and blocklist setting',()=>{
 assert.equal(filterActivity(jobs,{...activityDefaults,action:'replace'},false).length,0);
 assert.equal(filterActivity(jobs,{...activityDefaults,action:'replace'},true).length,1);
 assert.deepEqual(jobActions(jobs[4],true),[]);
 assert.deepEqual(jobActions(jobs[1],true),['retry','ignore']);
});
test('review only offers approval for broad muting, never replacement searches',()=>{
 const muting={title:'Example',status:'review',result:{error_code:'muting_review'}};
 const timing={...muting,result:{error_code:'subtitle_alignment_review'}};
 assert.deepEqual(jobActions(muting,true),['retry','review','ignore']);
 assert.deepEqual(jobActions(timing,true),['retry','ignore']);
 assert.deepEqual(filterActivity([muting,timing],{...activityDefaults,action:'review'},true),[muting]);
});
test('no matches is retryable and never offers replacement actions', () => {
 const entry={status:'no_matches',title:'Example',result:{outcome:'no_matches_found'}};
 assert.deepEqual(jobActions(entry,true),['retry','ignore']);
 assert.deepEqual(filterActivity([entry],{search:'',status:'no_matches',action:'retry'},true),[entry]);
});
test('skips and speech failures never offer replacement actions', () => {
 const skipped={title:'French movie',status:'skipped',result:{outcome:'skipped_language'}};
 assert.deepEqual(jobActions(skipped,true),[]);
 assert.deepEqual(filterActivity([skipped],{...activityDefaults,status:'skipped'},true),[skipped]);
 for (const error_code of ['speech_model','speech_model_missing','speech_unresolved','subtitle_language_mismatch','subtitle_coverage_suspect']) {
  assert.deepEqual(jobActions({status:'failed',result:{error_code}},true),['retry','ignore']);
 }
});
test('subtitle failures on manager files offer match, and replace only when enabled', () => {
 const failed={title:'Bad Monkey',status:'failed',kind:'sonarr',item_id:12,result:{error_code:'subtitle_language_mismatch'}};
 const review={...failed,status:'review',result:{error_code:'subtitle_alignment_review'}};
 assert.deepEqual(jobActions(failed,false,false),['retry','match','ignore']);
 assert.deepEqual(jobActions(failed,false,true),['retry','match','replace','ignore']);
 assert.deepEqual(jobActions(review,false,true),['retry','match','replace','ignore']);
 assert.deepEqual(jobActions({...failed,item_id:0},true,true),['retry','ignore']);
 assert.deepEqual(jobActions({...failed,kind:undefined},true,true),['retry','ignore']);
 assert.deepEqual(filterActivity([failed],{...activityDefaults,action:'replace'},true,false),[]);
 assert.deepEqual(filterActivity([failed],{...activityDefaults,action:'replace'},false,true),[failed]);
});

test('later completion resolves old problems across releases while preserving logs and history', () => {
 const old={id:1,kind:'radarr',item_id:42,title:'Saturday Night',path:'/old.mkv',status:'failed',result:{error:'Original failure'}};
 const done={...old,id:3,path:'/new.mkv',status:'completed',result:{output_path:'/clean.mkv'}};
 const entries=[done,{...old,id:4},old,{...old,id:2,status:'review'}];
 const resolved=resolveActivity(entries);
 assert.deepEqual(resolved.map(j=>j.status),['completed','failed','resolved','resolved']);
 assert.equal(resolved[2].result.error,'Original failure');
 assert.equal(resolved[2].resolved_by,3);
 assert.deepEqual(jobActions(resolved[2],true),[]);
 assert.deepEqual(filterActivity(resolved,{...activityDefaults,status:'failed'},true).map(j=>j.id),[4]);
 assert.equal(old.status,'failed');
});
test('resolution requires a later actual completion for the same manager item', () => {
 const old={id:1,kind:'sonarr',item_id:10,parent_id:2,title:'Same title',status:'blocked'};
 for (const change of [{item_id:11},{kind:'radarr'},{status:'no_matches'},{status:'review'},{id:0}]) {
  assert.equal(resolveActivity([old,{...old,id:2,status:'completed',...change}])[0].status,'blocked');
 }
 assert.equal(resolveActivity([old,{...old,id:2,status:'completed'}])[0].status,'resolved');
 assert.equal(resolveActivity([{...old,item_id:0},{...old,id:2,item_id:0,status:'completed'}])[0].status,'blocked');
});
test('hide completed removes only completed jobs unless Completed is chosen as the status', () => {
 const hide={...activityDefaults,hideCompleted:true};
 assert.deepEqual(filterActivity(jobs,hide,true).map(j=>j.id),[1,2,4,5]);
 assert.deepEqual(filterActivity(jobs,{...hide,status:'completed'},true).map(j=>j.id),[3]);
 assert.equal(activityDefaults.hideCompleted,false);
});
test('ignore is offered for jobs needing attention, is undone by retry, and can be hidden', () => {
 const ignored={id:9,title:'Foreign film',status:'ignored',result:{error_code:'subtitle_language_mismatch'}};
 assert.deepEqual(jobActions(ignored,true),['retry']);
 assert.deepEqual(jobActions({...ignored,status:'running'},true),[]);
 const hide={...activityDefaults,hideIgnored:true};
 assert.deepEqual(filterActivity([...jobs,ignored],hide,true).map(j=>j.id),[1,2,3,4,5]);
 assert.deepEqual(filterActivity([...jobs,ignored],{...hide,status:'ignored'},true),[ignored]);
 assert.deepEqual(filterActivity([...jobs,ignored],{...activityDefaults,action:'ignore'},true).map(j=>j.id),[1,2]);
});
