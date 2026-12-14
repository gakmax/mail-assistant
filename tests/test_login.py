"""AI 엔진 연결: the windowless login, both engines' state, and the 로그인 필요 chip."""
import io
import json
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from mail_assistant import services
from mail_assistant.core import Store, account_key
from mail_assistant.login import (DONE, FAILED, IDLE, MISSING, NEEDS_LOGIN, READY, UNKNOWN,
                                  WAITING, Login, asks_code, auto_engine, find_url,
                                  status_view)
from mail_assistant.webui import merge_config, trouble_chip

URL = 'https://claude.ai/oauth/authorize?code=true&client_id=abc&state=xyz'


class FakeProcess:
    """A CLI that prints `chunks` and then exits with `code` — or never, if code is None."""

    def __init__(self, chunks=(), code=0, hold=None):
        self.stdout = io.BytesIO(b''.join(chunk.encode('utf-8') for chunk in chunks))
        self.stdin = io.BytesIO()
        self.code = code
        self.hold = hold or threading.Event()
        self.killed = False
        if code is not None and hold is None:
            self.hold.set()

    def poll(self):
        if self.killed:
            return -9
        return self.code if self.hold.is_set() else None

    def kill(self):
        self.killed = True


def settle(login, *states, seconds=3.0):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if login.state in states:
            return login.state
        time.sleep(0.02)
    return login.state


class OutputTests(unittest.TestCase):
    def test_the_url_is_found_through_colour_codes_and_punctuation(self):
        printed = f'\x1b[1mBrowser didn\'t open? Use the url below:\x1b[0m\n\x1b[36m{URL}\x1b[0m.\n'
        self.assertEqual(find_url(printed), URL)
        self.assertEqual(find_url('nothing to see'), '')
        self.assertEqual(find_url('http://insecure.example'), '')

    def test_a_paste_prompt_is_recognised(self):
        self.assertTrue(asks_code('Paste code here if prompted > '))
        self.assertFalse(asks_code('Opening browser…'))


class StatusTests(unittest.TestCase):
    def test_each_state_has_one_sentence(self):
        self.assertEqual(status_view({'state': 'ready', 'plan': 'Claude Team 요금제'}),
                         (READY, '연결됨 · Claude Team 요금제'))
        self.assertEqual(status_view({'state': 'ready'}), (READY, '연결됨'))
        self.assertEqual(status_view({'state': 'login'}), (NEEDS_LOGIN, '로그인 필요'))
        self.assertEqual(status_view({'state': 'missing'}), (MISSING, '설치 안 됨'))
        self.assertEqual(status_view(None)[0], UNKNOWN)

    def test_only_an_unmade_choice_with_one_ready_engine_is_made(self):
        ready, out = {'state': READY}, {'state': NEEDS_LOGIN}
        self.assertEqual(auto_engine('', {'codex': out, 'claude': ready}), 'claude')
        self.assertEqual(auto_engine(None, {'codex': ready, 'claude': out}), 'codex')
        # Somebody chose — even the one that is not working — and that stands.
        self.assertIsNone(auto_engine('codex', {'codex': out, 'claude': ready}))
        # Both ready: the default stands. Neither: there is nothing to pick.
        self.assertIsNone(auto_engine('', {'codex': ready, 'claude': ready}))
        self.assertIsNone(auto_engine('', {'codex': out, 'claude': {'state': MISSING}}))

    def test_engine_status_never_raises_and_tells_missing_from_logged_out(self):
        with patch('mail_assistant.services.claude_command',
                   side_effect=services.EngineMissing('없어요')):
            self.assertEqual(services.engine_status('claude')['state'], 'missing')
        with patch('mail_assistant.services.claude_command', return_value=['claude']), \
             patch('mail_assistant.services.subprocess.run',
                   return_value=types.SimpleNamespace(returncode=0, stderr='',
                                                      stdout='{"loggedIn": false}')):
            self.assertEqual(services.engine_status('claude')['state'], 'login')
        with patch('mail_assistant.services.codex_command', return_value=['codex']), \
             patch('mail_assistant.services.subprocess.run', side_effect=OSError('boom')):
            found = services.engine_status('codex')
        self.assertEqual(found['state'], 'unknown')
        self.assertIn('boom', found['detail'])

    def test_a_codex_that_crashes_is_not_told_to_log_in(self):
        def answer(code, text):
            return types.SimpleNamespace(returncode=code, stdout=text, stderr='')

        for code, text, state in ((1, 'Not logged in', 'login'),
                                  (0, 'Logged in using an API key - sk-…', 'login'),
                                  (1, 'SyntaxError: Unexpected reserved word', 'unknown'),
                                  (0, 'Logged in using ChatGPT', 'ready')):
            with self.subTest(text=text), \
                 patch('mail_assistant.services.codex_command', return_value=['codex']), \
                 patch('mail_assistant.services.subprocess.run',
                       return_value=answer(code, text)):
                found = services.engine_status('codex')
                self.assertEqual(found['state'], state)
                if state == 'unknown':
                    self.assertIn('다시 설치', found['detail'])

    def test_a_ready_engine_names_its_plan_and_clears_the_chip(self):
        services.note_trouble('claude', '로그인해 주세요')
        self.addCleanup(services.clear_trouble)
        with patch('mail_assistant.services.claude_command', return_value=['claude']), \
             patch('mail_assistant.services.subprocess.run',
                   return_value=types.SimpleNamespace(
                       returncode=0, stderr='',
                       stdout=json.dumps({'loggedIn': True, 'subscriptionType': 'max'}))):
            found = services.engine_status('claude')
        self.assertEqual((found['state'], found['plan']), ('ready', 'Claude Max 요금제'))
        self.assertEqual(services.login_trouble({'engine': 'claude'}), '')

    def test_engine_status_does_not_wait_behind_an_analysis(self):
        """It reads a login, not a quota, so a held slot must not stop it."""
        services.CODEX_LOCK.acquire()
        try:
            with patch('mail_assistant.services.codex_command', return_value=['codex']), \
                 patch('mail_assistant.services.subprocess.run',
                       return_value=types.SimpleNamespace(returncode=0, stderr='',
                                                          stdout='Logged in using ChatGPT')):
                self.assertEqual(services.engine_status('codex')['state'], 'ready')
        finally:
            services.CODEX_LOCK.release()


class LoginTests(unittest.TestCase):
    def test_a_login_that_finishes_on_its_own_ends_done(self):
        hold = threading.Event()
        login = Login(lambda engine: FakeProcess([f'Open {URL}\n'], code=0, hold=hold))
        self.assertTrue(login.start('claude'))
        self.assertEqual(login.state, WAITING)
        deadline = time.monotonic() + 2
        while not login.url and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertEqual(login.url, URL)
        self.assertIn('브라우저에서 로그인을 마쳐 주세요', login.message)
        hold.set()
        self.assertEqual(settle(login, DONE), DONE)
        login.settle()
        self.assertEqual(login.state, IDLE)

    def test_a_second_login_is_refused_while_one_waits(self):
        hold = threading.Event()
        login = Login(lambda engine: FakeProcess(code=0, hold=hold))
        self.assertTrue(login.start('claude'))
        self.assertFalse(login.start('codex'))
        hold.set()
        settle(login, DONE)

    def test_a_cli_that_exits_badly_is_a_failure_that_says_try_again(self):
        login = Login(lambda engine: FakeProcess(['oops\n'], code=1))
        login.start('codex')
        self.assertEqual(settle(login, FAILED), FAILED)
        self.assertIn('다시 눌러 주세요', login.message)

    def test_a_launch_that_raises_fails_rather_than_hanging(self):
        def launch(engine):
            raise services.EngineMissing('Claude Code가 없어요.')
        login = Login(launch)
        login.start('claude')
        self.assertEqual(login.state, FAILED)
        self.assertIn('Claude Code가 없어요', login.message)

    def test_a_prompt_without_a_newline_still_asks_for_the_code(self):
        login = Login(lambda engine: FakeProcess([f'{URL}\n', 'Paste code here > '],
                                                 code=None))
        login.start('claude')
        deadline = time.monotonic() + 2
        while not login.asks and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertTrue(login.asks)
        self.assertTrue(login.send('  abc#123  '))
        self.assertEqual(login.process.stdin.getvalue(), b'abc#123\n')
        self.assertFalse(login.send('   '))
        login.cancel()

    def test_cancel_kills_the_process_and_the_late_exit_changes_nothing(self):
        login = Login(lambda engine: FakeProcess(code=None))
        login.start('claude')
        process = login.process
        self.assertTrue(login.cancel())
        self.assertTrue(process.killed)
        time.sleep(0.4)             # the watcher sees the kill and must stay quiet
        self.assertEqual(login.state, IDLE)
        self.assertEqual(login.message, '로그인을 취소했어요.')

    def test_a_login_left_alone_is_stopped(self):
        login = Login(lambda engine: FakeProcess(code=None), timeout=0.2)
        login.start('codex')
        self.assertEqual(settle(login, FAILED), FAILED)
        self.assertTrue(login.process.killed)
        self.assertIn('시간이 지나', login.message)

    def test_every_change_moves_the_revision_a_screen_polls(self):
        login = Login(lambda engine: FakeProcess(code=0))
        before = login.revision
        login.start('codex')
        settle(login, DONE)
        self.assertGreater(login.revision, before)

    def test_the_login_process_has_no_window_and_takes_the_subscription(self):
        with patch('mail_assistant.services.claude_command', return_value=['claude']), \
             patch('mail_assistant.services.subprocess.Popen') as popen, \
             patch.dict('os.environ', {'ANTHROPIC_API_KEY': 'k'}):
            services.login_process('claude')
        command, kwargs = popen.call_args[0][0], popen.call_args[1]
        self.assertEqual(command, ['claude', 'auth', 'login', '--claudeai'])
        self.assertNotIn('ANTHROPIC_API_KEY', kwargs['env'])
        self.assertEqual(kwargs['stdin'], services.subprocess.PIPE)
        self.assertNotIn('text', kwargs)       # binary: the pump reads chunks

    def test_only_an_https_page_is_opened(self):
        with patch('webbrowser.open', return_value=True) as opened:
            self.assertTrue(services.open_url(URL))
            self.assertFalse(services.open_url('file:///C:/Windows/system32/calc.exe'))
            self.assertFalse(services.open_url(''))
        self.assertEqual(opened.call_count, 1)


class TroubleTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(services.clear_trouble)

    def test_the_chip_is_the_workers_sentence_and_absent_without_one(self):
        self.assertEqual(trouble_chip(''), {'text': '', 'tip': '', 'shown': False})
        chip = trouble_chip('Claude Code에 로그인해 주세요.')
        self.assertEqual((chip['text'], chip['shown']), ('AI 로그인 필요', True))

    def test_switching_engine_hides_the_other_engines_trouble(self):
        services.note_trouble('claude', '로그인해 주세요')
        self.assertEqual(services.login_trouble({'engine': 'claude'}), '로그인해 주세요')
        self.assertEqual(services.login_trouble({'engine': 'codex'}), '')
        services.clear_trouble('codex')                  # someone else's clear
        self.assertTrue(services.login_trouble({'engine': 'claude'}))
        services.clear_trouble('claude')
        self.assertEqual(services.login_trouble({'engine': 'claude'}), '')

    def test_the_worker_says_login_raises_the_chip_and_files_no_crash_report(self):
        from tests.test_pipeline import CONFIG, mail
        from mail_assistant.worker import run
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder)
            store = Store(directory / 'mail.db')
            store.add(account_key(CONFIG), 'new', mail())
            store.db.close()
            stop = MagicMock()
            stop.is_set.side_effect = [False] * 6 + [True] * 10
            messages = []
            config = {**CONFIG, 'engine': 'claude',
                      'workbook': str(directory / 'test.xlsx'), 'interval': 180}
            with patch('mail_assistant.worker.fetch_mail', return_value='새 메일 0건 수집'), \
                 patch('mail_assistant.worker.read_password', return_value='test'), \
                 patch('mail_assistant.worker.write_briefing'), \
                 patch('mail_assistant.worker.Excel'), \
                 patch('mail_assistant.worker.report') as report, \
                 patch('mail_assistant.worker.check_login',
                       side_effect=services.LoginNeeded('Claude Code에 로그인해 주세요.')):
                run(config, directory, stop, messages.append)
        said = ' '.join(messages)
        self.assertIn('Claude Code에 로그인해 주세요. 5분 뒤에 다시 시도해요.', said)
        self.assertNotIn('Codex', said)
        self.assertFalse([c for c in report.call_args_list if '로그인' in str(c)])
        self.assertEqual(services.login_trouble(config), 'Claude Code에 로그인해 주세요.')


class MergeConfigTests(unittest.TestCase):
    def test_keys_the_form_does_not_hold_survive(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'config.json'
            config = {'email': 'a@b.c', 'webhook': 'kept', 'update_checked': 5}
            path.write_text(json.dumps(config), encoding='utf-8')
            merge_config(path, config, {'engine': 'claude'})
            stored = json.loads(path.read_text(encoding='utf-8'))
        self.assertEqual(stored, {'email': 'a@b.c', 'webhook': 'kept', 'update_checked': 5,
                                  'engine': 'claude'})
        self.assertEqual(config['engine'], 'claude')


if __name__ == '__main__':
    unittest.main()
