import json
import os
import time
from unittest.mock import patch

import pytest
from backend import catalog, output, service, store
from test_app import client, job


@pytest.mark.parametrize('name,tagged', [
    ('Show (edited by Bleeparr).mkv', True),
    ('Show (EDITED BY BLEEPARR).MP4', True),
    ('Show (eddited by bleeparr).avi', True),
    ('Show (profanity removed).mkv', True),
    ('Show.mkv', False),
    ('Show (edited by bleeparr) trailer.mkv', False),
])
def test_legacy_markers_do_not_require_completion_records(client, name, tagged):
    assert output.is_cleaned_copy(name) is tagged
    assert not output.is_processed(name)


def source(tmp_path, name):
    folder = tmp_path / 'media'
    folder.mkdir(exist_ok=True)
    path = folder / name
    path.write_bytes(b'original')
    os.utime(path, (time.time() - 300,) * 2)
    return path


def test_scan_skips_tagged_file_but_queues_fresh_release(client, tmp_path):
    tagged = source(tmp_path, 'Show (edited by Bleeparr).mkv')
    fresh = source(tmp_path, 'Show new release.mkv')
    files = [(5, 'Old', {'path': str(tagged)}), (6, 'Fresh', {'path': str(fresh)})]
    with patch.object(service.Arr, 'files', return_value=files):
        assert service.queue_item('sonarr', 1, {**store.settings(), 'sonarr_url': 'http://sonarr', 'sonarr_api_key': 'test'}) == 1
    assert [j['path'] for j in store.jobs()] == [str(fresh)]


def test_existing_queued_cleaned_copy_is_skipped_without_processing(client, tmp_path):
    tagged = source(tmp_path, 'Show (edited by Bleeparr).mkv')
    store.enqueue({**job(), 'path': str(tagged)})
    with patch.object(service.subprocess, 'Popen') as process, patch.object(output, 'plan') as plan:
        assert service.process_next_job(store.settings())
    process.assert_not_called()
    plan.assert_not_called()
    saved = store.jobs()[0]
    assert saved['status'] == 'skipped'
    assert saved['result']['outcome'] == 'already_processed'
    assert tagged.read_bytes() == b'original'
    with store.db() as db:
        assert db.execute('SELECT count(*) FROM processed_outputs').fetchone()[0] == 0


def test_audited_failed_output_still_queues_unmuted_recovery_source(client, tmp_path):
    failed = source(tmp_path, 'Show (edited by Bleeparr).mkv')
    original = source(tmp_path, 'Show original.mkv')
    with store.db() as db:
        db.execute('INSERT INTO legacy_recovery_inputs VALUES (?,?,?)',
                   (str(failed), json.dumps(output.signature(failed)), str(original)))
    with patch.object(service.Arr, 'files', return_value=[(5, 'Show', {'path': str(failed)})]):
        assert service.queue_item('sonarr', 1, {**store.settings(), 'sonarr_url': 'http://sonarr', 'sonarr_api_key': 'test'}) == 1
    assert store.jobs()[0]['path'] == str(original)


def test_publication_receipt_recovery_precedes_cleaned_copy_guard(client, tmp_path):
    tagged = source(tmp_path, 'Show (profanity removed).mkv')
    receipt = store.data_dir() / 'jobs' / '1' / 'delivery.json'
    receipt.parent.mkdir(parents=True)
    receipt.write_text('{}')
    result = {'success': True, 'output_path': str(tagged)}
    with patch.object(output, 'publish', return_value=result) as publish, patch.object(service, 'refresh_renamed_media', return_value=result):
        assert service.run_job({**job(), 'id': 1, 'path': str(tagged)}, store.settings()) == result
    publish.assert_called_once()


@pytest.mark.parametrize('table', ['processed_outputs', 'legacy_completions'])
def test_completion_survives_inode_change_but_changed_release_is_eligible(client, tmp_path, table):
    path = source(tmp_path, 'Show_CleanedWithCleanVid.mp4')
    actual = output.signature(path)
    recorded = [actual[0] + 1, actual[1] + 1, *actual[2:]]
    with store.db() as db:
        if table == 'legacy_completions':
            db.execute('INSERT INTO legacy_completions VALUES (?,?,?)', (str(path), json.dumps(recorded), time.time()))
        else:
            db.execute('INSERT INTO processed_outputs VALUES (?,?)', (str(path), json.dumps(recorded)))
    assert output.is_processed(path)
    assert output.is_cleaned_copy(path)
    assert not output.matches(path, recorded)  # Publication checks stay strict.
    store.save_settings({'sonarr_url': 'http://sonarr', 'sonarr_api_key': 'test'})
    with patch.object(service.Arr, 'library', return_value=[{'id': 1, 'title': 'Show', 'path': str(path.parent)}]):
        presented = catalog.library('sonarr')[0]
    assert presented['processed_files'] == 1
    assert presented['processing_states'] == ['processed']
    with patch.object(service.Arr, 'files', return_value=[(5, 'Show', {'path': str(path)})]):
        config = {**store.settings(), 'sonarr_url': 'http://sonarr', 'sonarr_api_key': 'test'}
        assert service.queue_item('sonarr', 1, config) == 0
        path.write_bytes(b'fresh replacement')
        assert not output.is_processed(path)
        assert service.queue_item('sonarr', 1, config) == 0  # New file must first stabilize.
        os.utime(path, (time.time() - 300,) * 2)
        assert service.queue_item('sonarr', 1, config) == 1
