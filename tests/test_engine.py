"""The analysis engine choice: Codex or Claude Code, behind one model_json()."""
import json
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from mail_assistant import services
from mail_assistant.settings import (CLAUDE, CLAUDE_MODELS, CODEX, DEFAULTS, engine_models,
                                     engine_name, engine_of, field_errors, grade_note,
                                     model_key, model_rows, normalize)
from mail_assistant.usage import Meter, claude_payload, plan_text, snapshot, view

SCHEMA = {'type': 'object', 'properties': {'reply': {'type': 'string'}},
          'required': ['reply'], 'additionalProperties': False}
# What `claude -p --output-format stream-json` printed for a real run, cut down to the
# events this reads — the init line and the assistant turn carry nothing it uses.
LIMITS = {'status': 'allowed', 'resetsAt': 1797223800, 'rateLimitType': 'five_hour',
          'overageStatus': 'rejected', 'isUsingOverage': False,
          'unifiedWindows': {'five_hour': {'utilization': 0.29, 'resetsAt': 1797223800,
                                           'status': 'allowed'},
                             'seven_day': {'utilization': 0.06, 'resetsAt': 1797685200,
                                           'status': 'allowed'}}}
BEFORE = 1797200000         # earlier than both windows' reset


def stream(answer=None, error=False, limits=LIMITS):
    events = [{'type': 'system', 'subtype': 'init', 'tools': ['StructuredOutput']},
              {'type': 'assistant', 'message': {'content': [{'type': 'text',
                                                             'text': '메일 본문 일부'}]}}]
    if limits is not None:
        events.append({'type': 'rate_limit_event', 'rate_limit_info': limits})
    events.append({'type': 'result', 'subtype': 'error_during_execution' if error else 'success',
                   'is_error': error, 'result': '메일 본문 일부',
                   'structured_output': answer})
    return '\n'.join(json.dumps(event, ensure_ascii=False) for event in events) + '\n'


def valid(values):
    base = {'email': 'a@b.c', 'host': 'h', 'port': '995', 'interval': '180',
            'workbook': r'C:\x\메일.xlsx', 'model': ''}
    return {**base, **values}


class ForgetsLimits(unittest.TestCase):
    def setUp(self):
        saved = dict(services.CLAUDE_SEEN)
        services.CLAUDE_SEEN.update(info=None, at=0.0, plan='')
        self.addCleanup(services.CLAUDE_SEEN.update, saved)


class EngineSettingTests(unittest.TestCase):
    def test_a_config_from_before_the_choice_runs_codex(self):
        for config in (None, {}, {'engine': ''}, {'engine': 'gpt'}, {'engine': 'CODEX'}):
            with self.subTest(config=config):
                self.assertEqual(engine_of(config), CODEX)
        self.assertEqual(engine_of({'engine': 'Claude'}), CLAUDE)
        self.assertEqual(engine_name({'engine': 'claude'}), 'Claude Code')
        self.assertEqual(engine_of(DEFAULTS), CODEX)
        self.assertEqual(DEFAULTS['engine'], '')    # unmade, so auto_engine may make it

    def test_each_engine_keeps_its_own_model(self):
        self.assertEqual((model_key(CODEX), model_key(CLAUDE)), ('model', 'claude_model'))
        saved = normalize(valid({'engine': 'claude', 'model': 'gpt-6-astra',
                                 'claude_model': 'sonnet'}))
        self.assertEqual((saved['engine'], saved['model'], saved['claude_model']),
                         ('claude', 'gpt-6-astra', 'sonnet'))

    def test_a_claude_model_is_one_argument_just_as_a_codex_one_is(self):
        self.assertIn('claude_model', field_errors(valid({'claude_model': 'son net'})))
        with self.assertRaises(ValueError):
            normalize(valid({'claude_model': 'son net'}))

    def test_an_engine_nobody_offered_is_refused_by_both_gates(self):
        self.assertIn('engine', field_errors(valid({'engine': 'gemini'})))
        with self.assertRaises(ValueError):
            normalize(valid({'engine': 'gemini'}))
        self.assertNotIn('engine', field_errors(valid({'engine': 'claude'})))

    def test_claude_offers_its_aliases_strongest_first_and_recommends_the_middle(self):
        rows = model_rows(engine_models(CLAUDE), '', CLAUDE)
        self.assertEqual([row['value'] for row in rows], ['', 'opus', 'sonnet', 'haiku'])
        self.assertEqual([row['value'] for row in rows if row['recommended']], ['sonnet'])
        self.assertEqual((rows[1]['power'], rows[3]['cost']), ('성능 높음', '사용량 적음'))
        self.assertIn('Claude Code', rows[0]['hint'])
        self.assertIn('Opus', grade_note(CLAUDE))

    def test_a_saved_claude_model_outside_the_list_keeps_its_row(self):
        rows = model_rows(CLAUDE_MODELS, 'fable', CLAUDE)
        self.assertEqual(rows[-1]['value'], 'fable')
        self.assertIn('Claude Code 목록에는 없어요', rows[-1]['hint'])


class ClaudeInvocationTests(ForgetsLimits):
    def run_claude(self, stdout, returncode=0, config=None, failure='응답을 받지 못했어요'):
        seen = {}

        def fake_run(command, **kwargs):
            seen.update(command=command, **kwargs)
            return types.SimpleNamespace(returncode=returncode, stdout=stdout, stderr='비밀')

        with patch('mail_assistant.services.claude_command', return_value=['claude']), \
             patch('mail_assistant.services.subprocess.run', side_effect=fake_run), \
             patch.dict('os.environ', {'ANTHROPIC_API_KEY': 'k', 'CLAUDECODE': '1',
                                       'CLAUDE_CONFIG_DIR': '/home/x/.claude'}):
            try:
                return services.claude_json('mail-test-', '프롬프트\n', {'body': '본문'},
                                            SCHEMA, failure, config or {}, None, 'low'), seen
            except RuntimeError as exc:
                return exc, seen

    def test_the_answer_is_the_structured_output_not_the_text(self):
        data, _ = self.run_claude(stream({'reply': '네'}))
        self.assertEqual(data, {'reply': '네'})

    def test_the_call_is_isolated_from_the_users_own_claude_setup(self):
        _, seen = self.run_claude(stream({'reply': '네'}), config={'claude_model': 'sonnet'})
        command = seen['command']
        for flag in ('-p', '--safe-mode', '--strict-mcp-config', '--no-session-persistence',
                     '--disable-slash-commands', '--verbose'):
            self.assertIn(flag, command)
        self.assertEqual(command[command.index('--tools') + 1], '')
        self.assertEqual(command[command.index('--output-format') + 1], 'stream-json')
        self.assertEqual(command[command.index('--effort') + 1], 'low')
        self.assertEqual(command[command.index('--model') + 1], 'sonnet')
        self.assertEqual(json.loads(command[command.index('--json-schema') + 1]), SCHEMA)
        self.assertEqual(command[command.index('--system-prompt') + 1], services.CLAUDE_SYSTEM)
        # The mail goes in on stdin, never on the command line.
        self.assertNotIn('본문', ' '.join(command))
        self.assertIn('본문', seen['input'])
        self.assertTrue(Path(seen['cwd']).name.startswith('mail-test-'))
        self.assertEqual(seen['timeout'], services.CLAUDE_TIMEOUT)

    def test_an_api_key_in_the_environment_is_not_what_gets_billed(self):
        _, seen = self.run_claude(stream({'reply': '네'}))
        self.assertNotIn('ANTHROPIC_API_KEY', seen['env'])
        self.assertNotIn('CLAUDECODE', seen['env'])
        # Where the login lives is exactly what must survive.
        self.assertEqual(seen['env']['CLAUDE_CONFIG_DIR'], '/home/x/.claude')

    def test_no_model_chosen_lets_the_cli_decide(self):
        _, seen = self.run_claude(stream({'reply': '네'}))
        self.assertNotIn('--model', seen['command'])

    def test_a_failed_run_says_the_callers_sentence_and_nothing_it_printed(self):
        for stdout, code in ((stream(None, error=True), 1), (stream(None), 0),
                             ('메일 본문 일부\n', 0), (stream({'reply': '네'}), 1)):
            with self.subTest(stdout=stdout[:40], code=code):
                error, _ = self.run_claude(stdout, code)
                self.assertIsInstance(error, RuntimeError)
                self.assertEqual(str(error), '응답을 받지 못했어요')

    def test_an_answer_outside_the_schema_is_refused(self):
        from jsonschema import ValidationError
        with self.assertRaises(ValidationError):
            with patch('mail_assistant.services.claude_command', return_value=['claude']), \
                 patch('mail_assistant.services.subprocess.run',
                       return_value=types.SimpleNamespace(returncode=0, stderr='',
                                                          stdout=stream({'other': 1}))):
                services.claude_json('mail-test-', '', {}, SCHEMA, '실패', {}, None, 'low')

    def test_the_reading_is_kept_even_when_the_run_failed(self):
        refused = dict(LIMITS, status='rejected')
        self.run_claude(stream(None, error=True, limits=refused), 1)
        self.assertEqual(services.CLAUDE_SEEN['info']['status'], 'rejected')
        self.assertGreater(services.CLAUDE_SEEN['at'], 0)

    def test_a_run_without_a_reading_leaves_the_last_one_alone(self):
        services.CLAUDE_SEEN.update(info=LIMITS, at=5.0)
        self.run_claude(stream({'reply': '네'}, limits=None))
        self.assertEqual(services.CLAUDE_SEEN['at'], 5.0)


class DispatchTests(ForgetsLimits):
    def test_every_feature_reaches_the_engine_the_config_names(self):
        with patch('mail_assistant.services.claude_json', return_value={'reply': 'c'}) as claude, \
             patch('mail_assistant.services.codex_json', return_value={'reply': 'x'}) as codex:
            self.assertEqual(services.chat_reply('질문', config={'engine': 'claude'}), 'c')
            self.assertEqual(services.chat_reply('질문', config={}), 'x')
            services.briefing({}, {'engine': 'claude'})
        self.assertEqual((claude.call_count, codex.call_count), (2, 1))

    def test_the_failure_sentences_no_longer_name_one_engine(self):
        for sentence in (services.ANALYSIS_FAILED,):
            self.assertNotIn('Codex', sentence)

    def test_the_login_check_asks_the_chosen_cli(self):
        def answer(text):
            return types.SimpleNamespace(returncode=0, stdout=text, stderr='')

        claude = {'engine': 'claude'}
        with patch('mail_assistant.services.claude_command', return_value=['claude']), \
             patch('mail_assistant.services.subprocess.run',
                   return_value=answer(json.dumps({'loggedIn': True,
                                                   'subscriptionType': 'team'}))) as run:
            self.assertEqual(services.login_state(claude),
                             ('연결됨', 'Claude Code에 Claude 계정으로 로그인돼 있어요.'))
        self.assertEqual(run.call_args[0][0], ['claude', 'auth', 'status'])
        self.assertEqual(services.CLAUDE_SEEN['plan'], 'team')
        for text in (json.dumps({'loggedIn': False}), '', 'not json'):
            with self.subTest(text=text), \
                 patch('mail_assistant.services.claude_command', return_value=['claude']), \
                 patch('mail_assistant.services.subprocess.run', return_value=answer(text)):
                state, detail = services.login_state(claude)
                self.assertEqual(state, '로그인 필요')
                self.assertIn('AI 엔진 카드에서 로그인', detail)

    def test_the_login_button_opens_the_chosen_clis_own_login(self):
        with patch('mail_assistant.services.claude_command', return_value=['claude']), \
             patch('mail_assistant.services.codex_command', return_value=['codex']):
            self.assertEqual(services.login_command({'engine': 'claude'})[0],
                             ['claude', 'auth', 'login'])
            self.assertEqual(services.login_command({})[0], ['codex', 'login'])

    def test_claude_is_found_where_its_installer_puts_it(self):
        with patch('mail_assistant.services.shutil.which', return_value=None), \
             patch('mail_assistant.services.Path.home', return_value=Path('/nowhere')):
            with self.assertRaises(RuntimeError) as caught:
                services.claude_command()
        self.assertIn('Claude Code가 없어요', str(caught.exception))


class ClaudeUsageTests(ForgetsLimits):
    def test_the_event_becomes_the_same_six_numbers_codex_gives(self):
        snap = snapshot(claude_payload(LIMITS, at=BEFORE, plan='team', now=BEFORE))
        self.assertEqual(snap['primary'], {'percent': 29, 'minutes': 300,
                                           'resets': 1797223800})
        self.assertEqual(snap['secondary']['percent'], 6)
        self.assertEqual((snap['plan'], snap['engine'], snap['blocked']),
                         ('team', 'claude', False))
        # Taken when the call came back, not when the meter happened to look.
        self.assertEqual(snap['at'], BEFORE)

    def test_the_chip_names_the_engine_and_its_plan(self):
        shown = view(snapshot(claude_payload(LIMITS, at=BEFORE, plan='max', now=BEFORE)),
                     now=BEFORE)
        self.assertEqual(shown['text'], 'Claude 사용량 29%')
        self.assertIn('Claude Max 요금제', shown['lines'])
        self.assertEqual(plan_text('plus'), 'ChatGPT Plus 요금제')
        self.assertEqual(plan_text('nonsense', 'claude'), '')

    def test_out_of_quota_is_the_events_own_answer(self):
        refused = dict(LIMITS, status='rejected')
        shown = view(snapshot(claude_payload(refused, at=BEFORE, now=BEFORE)), now=BEFORE)
        self.assertEqual(shown['text'], 'Claude 한도 도달')
        # And a full window that still says allowed is a measurement, not a refusal.
        full = {'unifiedWindows': {'five_hour': {'utilization': 1.0, 'status': 'allowed',
                                                 'resetsAt': 1797223800}}}
        self.assertFalse(snapshot(claude_payload(full, now=BEFORE))['blocked'])

    def test_a_window_whose_reset_has_passed_is_drawn_open(self):
        refused = dict(LIMITS, status='rejected')
        later = 1797300000      # after five_hour's reset, before seven_day's
        snap = snapshot(claude_payload(refused, at=BEFORE, now=later))
        self.assertEqual(snap['primary']['percent'], 0)
        self.assertEqual(snap['secondary']['percent'], 6)
        self.assertFalse(snap['blocked'])

    def test_anything_that_is_not_an_event_draws_nothing(self):
        for info in (None, {}, 'text', {'unifiedWindows': None},
                     {'unifiedWindows': {'five_hour': {'utilization': 'lots'}}}):
            with self.subTest(info=info):
                self.assertEqual(claude_payload(info), {})

    def test_before_the_first_call_there_is_nothing_to_read(self):
        self.assertEqual(services.claude_usage(), {})
        self.assertEqual(snapshot(services.model_usage({'engine': 'claude'})), {})

    def test_the_mark_moves_with_the_engine_and_with_each_reading(self):
        claude = {'engine': 'claude'}
        self.assertEqual(services.usage_mark({}), (CODEX, 0.0))
        first = services.usage_mark(claude)
        services.remember_limits([{'type': 'rate_limit_event', 'rate_limit_info': LIMITS}],
                                 at=BEFORE)
        self.assertNotEqual(services.usage_mark(claude), first)


class MeterMarkTests(unittest.TestCase):
    def test_switching_engine_drops_the_other_engines_reading_at_once(self):
        state = {'engine': 'codex'}
        codex = {'rateLimits': {'primary': {'usedPercent': 80, 'windowDurationMins': 300}}}
        reads = {'codex': codex, 'claude': {}}
        meter = Meter(lambda: reads[state['engine']], interval=10_000,
                      mark=lambda: state['engine'])
        meter.look()
        self.assertTrue(meter.view()['known'])
        self.assertFalse(meter.due())
        state['engine'] = 'claude'
        self.assertTrue(meter.due())          # the interval has not passed; the mark has
        meter.watch()
        # Claude has said nothing yet, and that is not Codex's 80%.
        self.assertFalse(meter.view()['known'])

    def test_without_a_mark_the_interval_alone_decides(self):
        meter = Meter(lambda: {}, interval=10_000)
        meter.look()
        self.assertFalse(meter.due())


if __name__ == '__main__':
    unittest.main()
