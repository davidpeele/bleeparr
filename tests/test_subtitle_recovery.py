"""Subtitle recovery tests use synthetic dialogue and mocked provider/speech calls."""
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from cli import bleeparr as cli, quality, subtitle_search
from test_subtitles import ENGLISH, FRENCH, write_subs
from test_app import client, job


def setup(tmp_path, *flags):
    video = tmp_path / 'Example.S01E03.mkv'
    video.write_bytes(b'original')
    args = cli.parser().parse_args(['--input', str(video), '--no-download-subs', *flags])
    scratch = tmp_path / 'scratch'
    scratch.mkdir()
    return args, scratch


def stream(index):
    return dict(index=index, codec_type='subtitle', codec_name='subrip',
                tags={'language': 'eng'}, disposition={})


def test_wrong_language_sidecar_recovers_with_embedded_track(tmp_path, monkeypatch):
    args, scratch = setup(tmp_path, '--check-subtitle-timing')
    sidecar = Path(args.input).with_suffix('.srt')
    write_subs(sidecar, [(1, 10)], FRENCH)
    monkeypatch.setattr(cli, 'run', lambda cmd: write_subs(Path(cmd[-1]), [(1, 10)]))
    alignment = Mock(return_value={'status': 'passed'})
    monkeypatch.setattr(quality, 'alignment', alignment)
    path, _, report = cli.select_subtitle(args, {'streams': [stream(4)]}, scratch, 1, 20)
    assert path.name == 'embedded-4.srt'
    assert [a['status'] for a in report['subtitle_attempts']] == ['rejected', 'accepted']
    assert report['subtitle_attempts'][0]['error_code'] == 'subtitle_language_mismatch'
    assert report['subtitle_alignment']['status'] == 'passed'
    assert sidecar.read_text().find('Nous') >= 0
    assert alignment.call_count == 1


def test_shifted_local_subtitles_try_next_track(tmp_path, monkeypatch):
    args, scratch = setup(tmp_path, '--check-subtitle-timing')
    write_subs(Path(args.input).with_suffix('.en.srt'), [(1, 10)])
    monkeypatch.setattr(cli, 'run', lambda cmd: write_subs(Path(cmd[-1]), [(1, 10)]))
    alignment = Mock(side_effect=[quality.QualityReview('subtitle_alignment_review', 'Wrong cut',
                                  {'subtitle_alignment': {'status': 'review'}}), {'status': 'passed'}])
    monkeypatch.setattr(quality, 'alignment', alignment)
    _, _, report = cli.select_subtitle(args, {'streams': [stream(4)]}, scratch, 1, 20)
    assert report['subtitle_source'] == 'embedded'
    assert report['subtitle_attempts'][0]['subtitle_alignment']['status'] == 'review'


def fake_search(command, timeout):
    destination = Path(command[command.index('--download-subtitle-candidates') + 3])
    destination.mkdir()
    entries = []
    for i in range(2):
        name = f'candidate-{i}.srt'
        write_subs(destination / name, [(1, 10)])
        entries.append(dict(file=name, subtitle_provider='example', subtitle_matches=['series', 'episode', 'season']))
    (destination / 'candidates.json').write_text(json.dumps(entries))


def test_online_alternative_must_pass_timing_even_when_guard_disabled(tmp_path, monkeypatch):
    args, scratch = setup(tmp_path, '--no-embedded-subs', '--temp-dir', str(tmp_path))
    args.no_download_subs = False
    monkeypatch.setattr(cli, 'run', fake_search)
    alignment = Mock(side_effect=[quality.QualityReview('subtitle_alignment_review', 'Wrong cut', {}), {'status': 'passed'}])
    monkeypatch.setattr(quality, 'alignment', alignment)
    path, _, report = cli.select_subtitle(args, {'streams': []}, scratch, 1, 20)
    assert alignment.call_count == 2
    assert report['subtitle_file'] == 'candidate-1.srt'
    assert report['subtitle_provider'] == 'example'
    assert report['subtitle_alignment']['status'] == 'passed'
    assert path == tmp_path / 'selected-subtitle.srt' and path.is_file()


def test_partial_downloads_survive_provider_timeout(tmp_path, monkeypatch):
    args, scratch = setup(tmp_path, '--no-embedded-subs')
    args.no_download_subs = False
    def timeout(command, limit):
        fake_search(command, limit)
        raise cli.ProcessingError('timeout', 'Provider stalled')
    monkeypatch.setattr(cli, 'run', timeout)
    monkeypatch.setattr(quality, 'alignment', Mock(return_value={'status': 'passed'}))
    _, _, report = cli.select_subtitle(args, {'streams': []}, scratch, 1, 20)
    assert report['subtitle_attempts'][0]['error_code'] == 'timeout'
    assert report['subtitle_source'] == 'downloaded'


def test_runtime_failure_stops_without_trying_another_candidate(tmp_path, monkeypatch):
    args, scratch = setup(tmp_path, '--check-subtitle-timing')
    write_subs(Path(args.input).with_suffix('.en.srt'), [(1, 10)])
    write_subs(Path(args.input).with_suffix('.srt'), [(1, 10)])
    alignment = Mock(side_effect=quality.QualityReview('speech_model', 'Decoder failed', {}))
    monkeypatch.setattr(quality, 'alignment', alignment)
    with pytest.raises(cli.ProcessingError) as caught:
        cli.select_subtitle(args, {'streams': []}, scratch, 1, 20)
    assert caught.value.code == 'speech_model' and alignment.call_count == 1


def test_explicit_subtitle_failure_is_not_silently_replaced(tmp_path, monkeypatch):
    args, scratch = setup(tmp_path)
    args.subtitle = str(tmp_path / 'manual.srt')
    write_subs(Path(args.subtitle), [(1, 10)], FRENCH)
    write_subs(Path(args.input).with_suffix('.en.srt'), [(1, 10)])
    with pytest.raises(cli.ProcessingError) as caught:
        cli.select_subtitle(args, {'streams': []}, scratch, 1, 20)
    assert caught.value.code == 'subtitle_language_mismatch'
    assert len(caught.value.details['subtitle_attempts']) == 1


def test_dry_run_recovers_locally_without_network_or_speech(tmp_path, monkeypatch):
    args, scratch = setup(tmp_path, '--dry-run', '--check-subtitle-timing')
    write_subs(Path(args.input).with_suffix('.en.srt'), [(1, 10)], FRENCH)
    write_subs(Path(args.input).with_suffix('.srt'), [(1, 10)])
    run = Mock(side_effect=AssertionError('Must stay offline'))
    monkeypatch.setattr(cli, 'run', run)
    monkeypatch.setattr(quality, 'alignment', run)
    _, _, report = cli.select_subtitle(args, {'streams': [stream(4)]}, None, 1, 20)
    assert report['subtitle_source'] == 'sidecar'
    assert run.call_count == 0


def test_exhaustion_reports_rejections_and_keeps_original(tmp_path, monkeypatch):
    args, scratch = setup(tmp_path)
    write_subs(Path(args.input).with_suffix('.en.srt'), [(1, 10)], FRENCH)
    write_subs(Path(args.input).with_suffix('.srt'), [(1, 10)], 'Hello')
    with pytest.raises(cli.ProcessingError) as caught:
        cli.select_subtitle(args, {'streams': []}, scratch, 1, 20)
    attempts = caught.value.details['subtitle_attempts']
    assert [a['status'] for a in attempts] == ['rejected', 'rejected', 'none_found', 'skipped']
    assert [a['subtitle_source'] for a in attempts[2:]] == ['embedded', 'provider_search']
    assert Path(args.input).read_bytes() == b'original'


def test_empty_online_search_is_recorded_and_logged(tmp_path, monkeypatch, capsys):
    args, scratch = setup(tmp_path, '--no-embedded-subs')
    args.no_download_subs = False
    def empty(command, timeout):
        destination = Path(command[command.index('--download-subtitle-candidates') + 3])
        destination.mkdir()
        (destination / 'candidates.json').write_text('[]')
    monkeypatch.setattr(cli, 'run', empty)
    with pytest.raises(cli.ProcessingError) as caught:
        cli.select_subtitle(args, {'streams': []}, scratch, 1, 20)
    assert caught.value.code == 'subtitle_missing'
    assert [a['status'] for a in caught.value.details['subtitle_attempts']] == ['no_results']
    assert 'Online subtitle search found 0 matching candidate(s)' in capsys.readouterr().out


def test_failed_online_search_is_not_also_reported_as_no_results(tmp_path, monkeypatch):
    args, scratch = setup(tmp_path, '--no-embedded-subs')
    args.no_download_subs = False
    def broken(command, timeout):
        raise cli.ProcessingError('processing', 'Provider error')
    monkeypatch.setattr(cli, 'run', broken)
    with pytest.raises(cli.ProcessingError) as caught:
        cli.select_subtitle(args, {'streams': []}, scratch, 1, 20)
    assert [a['status'] for a in caught.value.details['subtitle_attempts']] == ['failed']


@pytest.mark.parametrize('encoding', ['utf-8', 'utf-8-sig', 'utf-16', 'cp1252'])
def test_common_subtitle_encodings_are_readable(tmp_path, encoding):
    text = '1\n00:00:01,000 --> 00:00:02,000\nCafé déjà vu\n'
    path = tmp_path / 'example.srt'
    path.write_bytes(text.encode(encoding))
    assert cli.read_subtitles(path, 20)[0].content == 'Café déjà vu'


def test_undecodable_subtitle_is_still_invalid(tmp_path):
    path = tmp_path / 'example.srt'
    path.write_bytes(b'1\n00:00:01,000 --> 00:00:02,000\n\x81\x8d\x8f\n')
    with pytest.raises(cli.ProcessingError) as caught:
        cli.read_subtitles(path, 20)
    assert caught.value.code == 'invalid_subtitles'


def test_provider_identity_and_release_ranking():
    pytest.importorskip('subliminal')
    video = subtitle_search.search_video('Other.Name.S01E03.720p.WEB.mkv',
                                        {'title': 'Example', 'year': 2026, 'season': 1, 'episode': 3})
    assert video.series == 'Example' and video.episode == 3
    def sub(*matches):
        return SimpleNamespace(get_matches=lambda video: set(matches), foreign_only=False)
    identity = ['series', 'season', 'episode', 'year']
    close = subtitle_search.candidate_rank(sub(*identity), video)
    exact = subtitle_search.candidate_rank(sub(*identity, 'release_group', 'resolution'), video)
    assert exact[0] > close[0]
    assert subtitle_search.candidate_rank(sub('series', 'season', 'year'), video) is None
    assert subtitle_search.candidate_rank(sub('series', 'season', 'episode'), video) is None
    assert subtitle_search.candidate_rank(sub('hash'), video) is not None


def test_provider_downloads_are_ranked_deduplicated_and_bounded(tmp_path, monkeypatch):
    subliminal = pytest.importorskip('subliminal')
    from babelfish import Language
    from subliminal.core import ProviderPool
    video = subtitle_search.search_video('Example.S01E03.mkv', {})
    monkeypatch.setattr(subtitle_search, 'search_video', lambda *args: video)
    subtitles = [SimpleNamespace(provider_name='example', id=str(i), language=Language('eng'),
        text=ENGLISH, get_matches=lambda video: {'series', 'season', 'episode'}, foreign_only=False)
        for i in range(8)]
    monkeypatch.setattr(ProviderPool, 'list_subtitles', lambda *args: [subtitles[0], *subtitles])
    download = Mock(return_value=True)
    monkeypatch.setattr(ProviderPool, 'download_subtitle', download)
    monkeypatch.setattr(subliminal.region, 'configure', lambda *args: None)
    entries = subtitle_search.download_candidates('Example.S01E03.mkv', 'en', tmp_path)
    assert len(entries) == 5 and download.call_count == 5
    assert len({entry['subtitle_provider_id'] for entry in entries}) == 5
    assert json.loads((tmp_path / 'candidates.json').read_text()) == entries


def test_settings_and_worker_keep_discovery_identity_independent_of_title_guard(client, tmp_path, monkeypatch):
    from backend import service, store
    assert client.get('/api/settings').json()['download_subtitles'] is True
    assert client.put('/api/settings', json={'download_subtitles': False, 'verify_title': False}).status_code == 200
    assert store.settings()['download_subtitles'] is False
    video = tmp_path / 'media' / 'Example.mkv'
    video.parent.mkdir()
    video.write_bytes(b'original')
    monkeypatch.setenv('OUTPUT_DIR', str(tmp_path / 'cleaned'))
    identity = {'title': 'Example', 'season': 1, 'episode': 3, 'year': 2026}
    commands = []
    def launch(command, **kwargs):
        commands.append(command)
        Path(command[command.index('--result-json') + 1]).write_text(json.dumps(
            {'success': False, 'error_code': 'subtitle_missing'}))
        return SimpleNamespace(poll=lambda: 1, returncode=1)
    monkeypatch.setattr(service.subprocess, 'Popen', launch)
    result = service.run_job({**job(), 'id': 1, 'path': str(video), 'identity': identity}, store.settings())
    assert result['error_code'] == 'subtitle_missing'
    command = commands[0]
    assert '--no-download-subs' in command and '--expected-identity' not in command
    assert json.loads(command[command.index('--subtitle-identity') + 1]) == identity


def test_replacement_endpoints_accept_subtitle_review_and_report_conflicts(client):
    from backend import store
    assert client.get('/api/settings').json()['auto_replace_subtitles'] is False
    assert client.get('/api/status').json()['auto_replace_subtitles'] is False
    assert client.put('/api/settings', json={'auto_replace_subtitles': True}).status_code == 200
    assert client.get('/api/status').json()['auto_replace_subtitles'] is True
    store.enqueue(job())
    claimed = store.claim(3)
    assert store.finish(claimed, {'success': False, 'error_code': 'subtitle_alignment_review'}, store.settings()) == 'review'
    # The file does not exist, so the safety checks refuse with a readable reason.
    preview = client.get(f"/api/jobs/{claimed['id']}/replacement-preview")
    assert preview.status_code == 409 and 'changed or disappeared' in preview.json()['detail']
    assert client.post(f"/api/jobs/{claimed['id']}/replacement").status_code == 409


def test_search_report_explains_empty_results(tmp_path, monkeypatch, capsys):
    args, scratch = setup(tmp_path, '--no-embedded-subs')
    args.no_download_subs = False
    def listed_only(command, timeout):
        destination = Path(command[command.index('--download-subtitle-candidates') + 3])
        destination.mkdir()
        (destination / 'candidates.json').write_text('[]')
        (destination / 'search-report.json').write_text(json.dumps(dict(
            listed={'opensubtitlescom': 3, 'podnapisi': 1}, matched=2, download_failures=2,
            failed_providers=['opensubtitlescom'])))
    monkeypatch.setattr(cli, 'run', listed_only)
    with pytest.raises(cli.ProcessingError) as caught:
        cli.select_subtitle(args, {'streams': []}, scratch, 1, 20)
    error = caught.value.details['subtitle_attempts'][0]['error']
    assert '4 subtitle(s) listed' in error and '2 matched' in error and 'needs an account' in error
    assert 'Online subtitle search details:' in capsys.readouterr().out


def test_provider_search_writes_count_only_report(tmp_path, monkeypatch):
    subliminal = pytest.importorskip('subliminal')
    from babelfish import Language
    from subliminal.core import ProviderPool
    video = subtitle_search.search_video('Example.S01E03.mkv', {})
    monkeypatch.setattr(subtitle_search, 'search_video', lambda *args: video)
    subtitles = [SimpleNamespace(provider_name='example', id=str(i), language=Language('eng'), text=None,
        get_matches=lambda video: {'series', 'season', 'episode'} if i else {'series'}, foreign_only=False)
        for i in range(3)]
    monkeypatch.setattr(ProviderPool, 'list_subtitles', lambda *args: subtitles)
    monkeypatch.setattr(ProviderPool, 'download_subtitle', Mock(return_value=False))
    monkeypatch.setattr(subliminal.region, 'configure', lambda *args: None)
    assert subtitle_search.download_candidates('Example.S01E03.mkv', 'en', tmp_path) == []
    report = json.loads((tmp_path / 'search-report.json').read_text())
    assert report['listed'] == {'example': 3} and report['download_failures'] == report['matched']


def test_opensubtitles_password_is_hidden_and_passed_only_through_environment(client, tmp_path, monkeypatch):
    from backend import service, store
    assert client.put('/api/settings', json={'opensubtitles_username': 'viewer', 'opensubtitles_password': 'secret'}).status_code == 200
    data = client.get('/api/settings').json()
    assert data['opensubtitles_username'] == 'viewer'
    assert data['opensubtitles_password'] == '' and data['opensubtitles_password_configured']
    client.put('/api/settings', json={'opensubtitles_password': ''})
    assert store.settings()['opensubtitles_password'] == 'secret'
    video = tmp_path / 'media' / 'Example.mkv'
    video.parent.mkdir()
    video.write_bytes(b'original')
    monkeypatch.setenv('OUTPUT_DIR', str(tmp_path / 'cleaned'))
    launches = []
    def launch(command, **kwargs):
        launches.append((command, kwargs))
        Path(command[command.index('--result-json') + 1]).write_text(json.dumps({'success': False, 'error_code': 'subtitle_missing'}))
        return SimpleNamespace(poll=lambda: 1, returncode=1)
    monkeypatch.setattr(service.subprocess, 'Popen', launch)
    service.run_job({**job(), 'id': 1, 'path': str(video), 'identity': {'title': 'Example'}}, store.settings())
    command, kwargs = launches[0]
    assert 'secret' not in ' '.join(command)
    assert kwargs['env']['OPENSUBTITLES_USERNAME'] == 'viewer' and kwargs['env']['OPENSUBTITLES_PASSWORD'] == 'secret'


def test_provider_pool_receives_opensubtitles_account(tmp_path, monkeypatch):
    subliminal = pytest.importorskip('subliminal')
    from subliminal.core import ProviderPool
    monkeypatch.setattr(subtitle_search, 'search_video', lambda *args: subtitle_search.Path('x'))
    monkeypatch.setattr(subliminal.region, 'configure', lambda *args: None)
    seen = {}
    original = ProviderPool.__init__
    def init(self, *args, **kwargs):
        seen.update(kwargs.get('provider_configs') or {})
        original(self, *args, **kwargs)
    monkeypatch.setattr(ProviderPool, '__init__', init)
    monkeypatch.setattr(ProviderPool, 'list_subtitles', lambda *args: [])
    monkeypatch.delenv('OPENSUBTITLES_USERNAME', raising=False)
    subtitle_search.download_candidates('Example.S01E03.mkv', 'en', tmp_path / 'a')
    assert seen == {}
    monkeypatch.setenv('OPENSUBTITLES_USERNAME', 'viewer')
    monkeypatch.setenv('OPENSUBTITLES_PASSWORD', 'secret')
    subtitle_search.download_candidates('Example.S01E03.mkv', 'en', tmp_path / 'b')
    assert seen == {'opensubtitlescom': {'username': 'viewer', 'password': 'secret'}}
    assert json.loads((tmp_path / 'b' / 'search-report.json').read_text())['opensubtitles_account'] is True
