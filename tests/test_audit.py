import importlib.util
import json
import os
import re
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from tw_ubn_validation_claim_audit.audit import audit, claims, evidence, prose
from tw_ubn_validation_claim_audit.phrases import UBNVALIDATION, NOUBNVALIDATION, GENERIC_NAMES


class AuditTests(unittest.TestCase):
    def test_phrases(self):
        for items, count in ((UBNVALIDATION, 50), (NOUBNVALIDATION, 24), (GENERIC_NAMES, 24)):
            self.assertEqual(len(items), count)
            self.assertEqual(len(set(items)), count)
        for phrase in NOUBNVALIDATION:
            self.assertTrue(any(p in phrase for p in UBNVALIDATION), phrase)
            self.assertEqual(claims(phrase), (False, True))
        for phrase in UBNVALIDATION:
            self.assertEqual(claims(phrase), (True, False), phrase)
        self.assertEqual(claims('Does not validate UBN; verify UBN number.'), (True, True))
        self.assertEqual(claims(prose('```\nvalidate ubn\n```')), (False, False))

    def test_evidence(self):
        for source in ('import stdnum.tw.ubn\nstdnum.tw.ubn.validate(x)', 'from stdnum.tw import ubn as card\ncard.is_valid(x)', 'from stdnum.tw.ubn import validate as check\ncheck(x)', 'from custom import is_valid_ubn\nis_valid_ubn(x)', 'obj.check_unified_business_number(x)'):
            self.assertTrue(evidence(source), source)
        for source in ('from stdnum.tw.ubn import validate\nvalidate = other\nvalidate(x)', 'from stdnum.tw import ubn\nubn = other\nubn.validate(x)', 'def validate(x): pass\nvalidate(x)', 'broken !'):
            self.assertFalse(evidence(source), source)

    def test_findings_and_cli(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'README.md').write_text('We validate UBN.\n')
            (root / 'tests').mkdir()
            (root / 'tests/test_sample.py').write_text('from stdnum.tw.ubn import validate\nvalidate(x)\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            cmd = [sys.executable, '-m', 'tw_ubn_validation_claim_audit', 'audit', temp]
            env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'))
            def run(*args):
                return subprocess.run(cmd + list(args), env=env, text=True, capture_output=True)
            finding = 'documented-tw-ubn-validation-claim-false'
            self.assertEqual(run().returncode, 2)
            self.assertEqual(run('--fail-on', finding).returncode, 1)
            self.assertEqual(run('--ignore', finding).returncode, 0)
            self.assertEqual(json.loads(run('--json', '--verbose').stdout)['findings'][0]['id'], finding)
            (root / 'app.py').write_text('from stdnum.tw.ubn import is_valid\nis_valid(x)\n')
            (root / 'README.md').write_text('It does not validate UBN.\n')
            self.assertEqual(audit(root)['findings'][0]['id'], 'documented-no-tw-ubn-validation-claim-false')
            self.assertEqual(run().returncode, 2)
            self.assertEqual(run('--bad').returncode, 1)
            self.assertEqual(run(str(root / 'missing')).returncode, 1)

    def test_self_audit_and_text(self):
        self.assertFalse(audit(ROOT)['findings'])
        self.assertEqual(claims(prose((ROOT / 'README.md').read_text())), (False, False))
        for path in ROOT.rglob('*'):
            if path.is_file() and '__pycache__' not in path.parts and path.suffix != '.pyc' and 'dist' not in path.parts:
                text = path.read_text(errors='ignore').lower()
                for banned in ('paki' + 'stan', 'paki' + 'stani', 'c' + 'nic', 'computer' + 'ised'):
                    self.assertIsNone(re.search(r'(?<![a-z])' + banned + r'(?![a-z])', text), str(path))

    def test_version(self):
        env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'))
        result = subprocess.run([sys.executable, '-m', 'tw_ubn_validation_claim_audit', '--version'], env=env, text=True, capture_output=True)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, '0.1.0'))


@unittest.skipUnless(importlib.util.find_spec('stdnum'), 'python-stdnum not installed')
class LiveFacts(unittest.TestCase):
    def test_ubn(self):
        from stdnum.tw import ubn
        from stdnum.exceptions import InvalidLength, InvalidFormat, InvalidChecksum
        for name in ('validate', 'is_valid', 'compact', 'clean', 'format', 'calc_checksum'):
            self.assertTrue(callable(getattr(ubn, name)))
        for name in ('calc_check_digit', 'checksum', 'mask', 'info'):
            self.assertFalse(hasattr(ubn, name), name)
        for value in ('00501503', ' 0050150 3 ', '0050-1503', '12345675',
                      '12345676', '00000000', '22099131', '04595257',
                      '10000078',
                      '\uff10\uff10\uff15\uff10\uff11\uff15\uff10\uff13'):
            self.assertTrue(ubn.is_valid(value), value)
        cases = ((InvalidLength, ('12345', '0050150', '005015033', '',
                                  '0050/1503', '0050.1503', 'ABC')),
                 (InvalidFormat, ('0050150A', 'ABCDEFGH', '1234567A')),
                 (InvalidChecksum, ('00501502', '11111111', '12345678', '10000008')))
        for exception, values in cases:
            for value in values:
                with self.subTest(value=value), self.assertRaises(exception):
                    ubn.validate(value)
        self.assertEqual(ubn.compact(' 0050150 3 '), '00501503')
        self.assertEqual(ubn.validate('0050-1503'), '00501503')
        self.assertEqual(ubn.format(' 0050150 3 '), '00501503')
        self.assertEqual(ubn.calc_checksum('00501503'), 0)
        self.assertEqual(ubn.calc_checksum('12345675'), 9)


if __name__ == '__main__':
    unittest.main()
