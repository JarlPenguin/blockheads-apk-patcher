import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from urllib.parse import parse_qsl, quote

from patching import profile, providers


PORT = 'email=jarlpenguin'
SUBJECT = 'Invite%20A%26B%20%2B%20C'
BODY = ('Click%20the%20link%20below%20from%20your%20mobile%20device'
        '%20join%20my%20world%20in%20The%20Blockheads!%0D%0A%0D%0A')
PREFIX = f'mailto:?to=&subject={SUBJECT}&body={BODY}'
JOIN = 'http://theblockheads.net/join.php?'


class EmailTests(unittest.TestCase):
    def test_replacement_and_rollback(self):
        share = 'ShareUI.alertView:didDismissWithButtonIndex:'
        url = 'NSURL.URLWithString:'
        with tempfile.TemporaryDirectory() as tmp:
            def prepare(plan):
                patch, sources, java = profile.prepare(Path(tmp), plan.enabled, plan.libraries)
                fixes = next(p for p in sources if p.name == 'fixes.c').read_bytes()
                screen = next(p for p in java if p.name == 'Screen.java').read_bytes()
                return fixes, patch.read_bytes(), screen

            for preset in ('split', 'candidate'):
                with self.subTest(preset=preset):
                    control = providers.resolve(preset)
                    full = prepare(control)
                    self.assertEqual(control.hooks[share], ['email=moyai'])
                    self.assertIn(b'share_clicked', full[0])
                    off = providers.resolve(preset, disable=['email'])
                    stock = prepare(off)
                    self.assertNotIn(share, off.hooks)
                    self.assertNotIn(b'share_clicked', stock[0])
                    port = providers.resolve(preset, overrides=[PORT])
                    fixes, patch, screen = prepare(port)
                    self.assertEqual(port.hooks, {**off.hooks, url: [PORT]})
                    self.assertEqual((fixes, patch), stock[:2])
                    self.assertEqual(screen.count(b'"mailinvitefix"'), 1)
                    self.assertEqual(screen.replace(b'"mailinvitefix", ', b''), stock[2])
                    module, = port.modules
                    self.assertEqual(module.initialization, ('constructor',))
                    self.assertFalse(module.jni or module.edits or module.java or module.resources)
                    self.assertEqual(prepare(providers.resolve(preset)), full)


@unittest.skipUnless(shutil.which('cc'), 'host C compiler unavailable')
class InviteRewriteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Compile just the original pure C routine and its constants. No Android
        # headers, constructor or Objective-C runtime are needed for this test.
        module, = providers.resolve(overrides=[PORT]).modules
        source = module.sources[0].read_text(encoding='utf-8')
        start = source.index('static const char kMailPrefix')
        end = source.index('static id my_URLWithString', start)
        harness = '''
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
''' + source[start:end] + '''
int main(int argc, char **argv) {
    char *out = rewrite_invite_mailto(argc > 1 ? argv[1] : NULL);
    if (out) fputs(out, stdout);
    free(out);
    return 0;
}
'''
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.exe = Path(tmp.name) / 'invite'
        subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror',
                        '-x', 'c', '-', '-o', cls.exe], input=harness, text=True, check=True)

    def rewrite(self, *args):
        return subprocess.check_output([self.exe, *args], timeout=5).decode('utf-8')

    def test_one_mailto_decode_recovers_copy_link(self):
        for query in ('ip=192.0.2.1&port=15151&name=A%20%26%20B',
                      'id=42&name=Été+雪🌍#-._~%2F'):
            with self.subTest(query=query):
                link = JOIN + query
                result = self.rewrite(PREFIX + link)
                fixed = PREFIX.replace('device%20join', 'device%20to%20join')
                self.assertEqual(result, fixed + quote(link, safe=''))
                fields = parse_qsl(result.removeprefix('mailto:?'), keep_blank_values=True)
                body = ('Click the link below from your mobile device to join my world '
                        'in The Blockheads!\r\n\r\n' + link)
                self.assertEqual(fields, [('to', ''), ('subject', 'Invite A&B + C'), ('body', body)])
                self.assertEqual(self.rewrite(result), '')

    def test_non_invites_need_no_replacement(self):
        self.assertEqual(self.rewrite(), '')
        link = JOIN + 'id=42&name=Test'
        for raw in ('', link, 'mailto:support@example.org', PREFIX, PREFIX + quote(link, safe=''),
                    PREFIX + 'https://example.org/', PREFIX.replace('Click', 'Tap') + link,
                    PREFIX.replace('to=&', '') + link):
            with self.subTest(raw=raw):
                self.assertEqual(self.rewrite(raw), '')
