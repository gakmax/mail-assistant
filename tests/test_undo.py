"""되돌리기: what a delete keeps, how restore() puts it back, and the toast's key."""
import json
import tempfile
import unittest
from pathlib import Path

from mail_assistant.core import (HANDLED, PROGRESS, ROOM_MARK, ROWID, Store, account_key,
                                 merge_kept)
from mail_assistant.webui import (UNDO_EVENT, UNDO_SECONDS, UndoBook, moved_to,
                                  undo_script)
from tests.test_pipeline import CONFIG, mail

ACCOUNT = account_key(CONFIG)


class Clock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now


class StoreCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = Store(Path(folder.name) / 'mail.db')
        self.addCleanup(self.store.db.close)

    def add_mail(self, uid):
        return self.store.add(ACCOUNT, uid, mail())


class RestoreTests(StoreCase):
    def test_a_deleted_mail_comes_back_with_its_chat_its_memo_and_its_place(self):
        first, second, third = (self.add_mail(uid) for uid in ('u1', 'u2', 'u3'))
        self.store.add_chat(ACCOUNT, 'user', '질문', mail_id=second)
        note = self.store.add_note(ACCOUNT, '메모', mail_id=second)
        order = [row['id'] for row in self.store.page(ACCOUNT)]

        kept = self.store.delete([second])
        self.assertIsNone(self.store.detail(second))
        self.assertEqual(self.store.notes(ACCOUNT)[0]['mail_id'], '')

        self.assertEqual(self.store.restore(kept), 2)       # the mail and its one turn
        self.assertEqual([row['id'] for row in self.store.page(ACCOUNT)], order)
        self.assertEqual(len(self.store.chat(ACCOUNT, second)), 1)
        self.assertEqual(self.store.notes(ACCOUNT)[0]['mail_id'], second)
        self.assertEqual(note, self.store.notes(ACCOUNT)[0]['id'])

    def test_a_memo_moved_elsewhere_meanwhile_is_not_pulled_back(self):
        ident = self.add_mail('u1')
        note = self.store.add_note(ACCOUNT, '메모', mail_id=ident)
        kept = self.store.delete([ident])
        other = self.add_mail('u2')
        self.store.db.execute('UPDATE note SET mail_id=? WHERE id=?', (other, note))
        self.store.restore(kept)
        self.assertEqual(self.store.notes(ACCOUNT)[0]['mail_id'], other)

    def test_a_rowid_taken_meanwhile_costs_the_place_not_the_row(self):
        """sqlite hands the highest rowid out again, and the worker collects meanwhile."""
        self.add_mail('u1')
        last = self.add_mail('u2')
        kept = self.store.delete([last])
        newcomer = self.add_mail('u3')       # likely takes the freed rowid
        self.assertEqual(self.store.restore(kept), 1)
        ids = {row['id'] for row in self.store.page(ACCOUNT)}
        self.assertTrue(ids >= {last, newcomer})
        # And a second restore of the same snapshot still adds nothing.
        self.assertEqual(self.store.restore(kept), 0)

    def test_restoring_twice_restores_once(self):
        ident = self.store.add_todo(ACCOUNT, '할 일')
        kept = self.store.delete_todo(ident)
        self.assertEqual(self.store.restore(kept), 1)
        self.assertEqual(self.store.restore(kept), 0)
        self.assertEqual(len(self.store.todos(ACCOUNT)), 1)

    def test_every_hand_made_thing_comes_back_under_its_own_id(self):
        cases = (('note', lambda: self.store.add_note(ACCOUNT, '메모'),
                  self.store.delete_note, lambda: self.store.notes(ACCOUNT)),
                 ('event', lambda: self.store.add_event(ACCOUNT, '방문', deadline='2026-12-20'),
                  self.store.delete_event, lambda: self.store.events(ACCOUNT)),
                 ('contact', lambda: self.store.add_contact(ACCOUNT, 'kim@x.com', '김과장'),
                  self.store.delete_contact, lambda: self.store.contacts(ACCOUNT)),
                 ('money', lambda: self.store.add_money(ACCOUNT, '90,000', 'KRW'),
                  self.store.delete_money, lambda: self.store.money(ACCOUNT)))
        for name, add, delete, rows in cases:
            with self.subTest(name=name):
                ident = add()
                kept = delete(ident)
                self.assertEqual(list(rows()), [])
                self.store.restore(kept)
                self.assertEqual([row['id'] for row in rows()], [ident])

    def test_a_dropped_room_returns_with_its_name_and_turns(self):
        room = self.store.new_room(ACCOUNT, '견적 정리')
        self.store.add_chat(ACCOUNT, 'user', '질문', mail_id=room)
        self.store.add_chat(ACCOUNT, 'assistant', '답', mail_id=room)
        kept = self.store.drop_room(ACCOUNT, room)
        self.assertEqual(self.store.chat(ACCOUNT, room), [])
        self.assertEqual(self.store.restore(kept), 3)
        self.assertEqual(len(self.store.chat(ACCOUNT, room)), 2)
        self.assertTrue(str(room).startswith(ROOM_MARK))
        self.assertIs(self.store.drop_room(ACCOUNT, 'not-a-room'), False)

    def test_what_a_move_overwrites_can_be_read_first(self):
        ident = self.add_mail('u1')
        self.store.set_handled(ident, PROGRESS)
        self.assertEqual(self.store.handled_of([ident, ident, '']), {ident: PROGRESS})
        task = self.store.add_todo(ACCOUNT, '할 일')
        self.store.set_todo_state(task, HANDLED)
        self.assertEqual(self.store.todo_state_of(task), HANDLED)
        self.assertEqual(self.store.todo_state_of(999), '')

    def test_only_the_tables_undo_knows_can_be_written_back(self):
        with self.assertRaises(ValueError):
            self.store.keep_rows('seen', '1=1', ())
        forged = {'rows': [('seen', [{ROWID: 1, 'account': 'a', 'uid': 'x'}])]}
        self.assertEqual(self.store.restore(forged), 0)

    def test_nothing_kept_restores_nothing(self):
        self.assertEqual(self.store.restore(None), 0)
        self.assertEqual(self.store.restore(self.store.delete([])), 0)
        self.assertEqual(merge_kept(None, {'rows': [], 'links': [(1, 'x')]})['links'],
                         [(1, 'x')])


class UndoBookTests(unittest.TestCase):
    def test_a_key_is_taken_once(self):
        book = UndoBook(clock=Clock())
        key = book.keep(lambda: 'done', reload=True)
        work, reload = book.take(key)
        self.assertEqual((work(), reload), ('done', True))
        self.assertIsNone(book.take(key))
        self.assertIsNone(book.take('nonsense'))
        self.assertIsNone(book.take(None))

    def test_a_key_past_its_time_is_gone(self):
        clock = Clock()
        book = UndoBook(seconds=15, clock=clock)
        key = book.keep(lambda: None)
        clock.now += 14.9
        self.assertIsNotNone(book.take(key))
        late = book.keep(lambda: None)
        clock.now += 15
        self.assertIsNone(book.take(late))

    def test_old_keys_are_swept_when_new_ones_arrive(self):
        clock = Clock()
        book = UndoBook(seconds=1, clock=clock)
        book.keep(lambda: None)
        clock.now += 2
        book.keep(lambda: None)
        self.assertEqual(len(book.items), 1)

    def test_the_server_outlives_the_button(self):
        self.assertGreater(UndoBook().seconds, UNDO_SECONDS)


class ScriptTests(unittest.TestCase):
    def test_the_toast_carries_its_key_to_the_event_and_escapes_the_message(self):
        message = '메모를 "지웠어요"</script>\n'
        script = undo_script(message, 'done', 'abc123')
        start = script.index('(Object.assign(') + len('(Object.assign(')
        options = json.loads(script[start:script.index(', {actions:')])
        self.assertEqual(options['message'], message)
        self.assertEqual(options['timeout'], UNDO_SECONDS * 1000)
        self.assertEqual(options['classes'], 'ma-toast ma-toast--done')
        self.assertEqual(options['icon'], 'check_circle')
        self.assertIn(f'emitEvent({json.dumps(UNDO_EVENT)}, "abc123")', script)
        self.assertIn('되돌리기', script)

    def test_a_key_cannot_break_out_of_its_string(self):
        script = undo_script('x', '', '"); alert(1); ("')
        self.assertIn(json.dumps('"); alert(1); ("'), script)
        self.assertEqual(json.loads(script[script.index('(Object.assign(') + 15:
                                           script.index(', {actions:')])['classes'],
                         'ma-toast')


class ParticleTests(unittest.TestCase):
    def test_each_lane_takes_its_own_particle(self):
        self.assertEqual((moved_to(''), moved_to(PROGRESS), moved_to(HANDLED)),
                         ('대기로', '진행으로', '완료로'))
        self.assertEqual(moved_to('unknown'), '')


if __name__ == '__main__':
    unittest.main()
