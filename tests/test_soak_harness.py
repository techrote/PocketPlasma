"""Host regression for the optional soak's asynchronous import precondition.

Execute its actual import branch without loading Playwright. The minimal page
model deliberately keeps the old replay visible while file I/O is pending.
"""
import ast
from pathlib import Path
import unittest


def import_branch():
    source = Path(__file__).with_name('browser_soak.py').read_text(encoding='utf-8')
    function = next(node for node in ast.parse(source).body
                    if isinstance(node, ast.FunctionDef) and node.name == 'exercise_cycle')
    branch = next(node for node in function.body if isinstance(node, ast.If)
                  and any(isinstance(child, ast.Attribute) and child.attr == 'set_input_files'
                          for child in ast.walk(node)))
    return compile(ast.Module(body=[branch], type_ignores=[]), '<actual soak import branch>', 'exec')


class DeferredImportPage:
    def __init__(self, accepted):
        self.accepted = accepted
        self.playing = True
        self.pending = False
        self.imported = False
        self.status = 'Motion replay running. Old timeline.'
        self.events = []

    def locator(self, selector):
        page = self

        class Element:
            def click(self):
                if selector != '#pp-play':
                    raise AssertionError(selector)
                page.playing = not page.playing
                page.status = 'Replay paused. Motion is neutral.'
                page.events.append('old replay paused')

            def set_input_files(self, _):
                if selector != '#pp-file':
                    raise AssertionError(selector)
                page.pending = True
                page.events.append('file read started')

        return Element()

    def evaluate(self, expression):
        if 'pp-status' in expression:
            return {'mode': 'replay', 'replay': {'playing': self.playing}, 'status': self.status}
        if 'replay' in expression and 'playing' in expression:
            return self.playing
        raise AssertionError(expression)

    def wait_for_function(self, expression, **_):
        if 'pp-file' in expression:
            self.pending = False
            self.imported = self.accepted
            if self.accepted:
                self.playing = True
                self.status = 'Motion replay running. Imported timeline.'
            else:
                self.status = 'Replay: fixture rejected import'
            self.events.append('file read completed')
        elif "mode === 'replay'" not in expression:
            raise AssertionError(expression)
        # mode === replay alone is already satisfied by the old timeline.


class SoakImportTests(unittest.TestCase):
    def test_import_is_counted_only_after_the_new_timeline_has_loaded(self):
        page, result = DeferredImportPage(True), {'large_take_imports': 0}
        exec(import_branch(), {'page': page, 'index': 0, 'take': b'fixture', 'result': result})
        self.assertFalse(page.pending)
        self.assertTrue(page.imported)
        self.assertEqual(page.events, ['old replay paused', 'file read started', 'file read completed'])
        self.assertEqual(result['large_take_imports'], 1)

    def test_a_rejected_import_cannot_be_counted_as_the_unchanged_prior_replay(self):
        page, result = DeferredImportPage(False), {'large_take_imports': 0}
        with self.assertRaises(AssertionError):
            exec(import_branch(), {'page': page, 'index': 0, 'take': b'fixture', 'result': result})
        self.assertFalse(page.playing)
        self.assertEqual(result['large_take_imports'], 0)


if __name__ == '__main__':
    unittest.main()
