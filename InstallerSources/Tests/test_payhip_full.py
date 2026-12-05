"""Guard the store preparer's integrity and existing-installation boundaries."""
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO/'InstallerSources/Payhip'), str(REPO/'InstallerSources/Windows')]
import prepare


def row(name, data):
    return dict(path=name, bytes=len(data), sha256=hashlib.sha256(data).hexdigest(), type='file')


class PayhipPreparation(unittest.TestCase):
    def test_transient_publish_lock_retries_without_overwriting(self):
        from unittest.mock import Mock
        stage=Mock();final=Mock();final.exists.return_value=False
        stage.rename.side_effect=[PermissionError('busy'),PermissionError('busy'),None]
        with patch.object(prepare.time,'sleep') as sleep:
            prepare.publish_stage(stage,final)
        self.assertEqual(stage.rename.call_count,3)
        self.assertEqual(sleep.call_count,2)

    def test_output_appearing_during_retry_is_preserved(self):
        from unittest.mock import Mock
        stage=Mock();final=Mock();final.exists.side_effect=[False,True]
        stage.rename.side_effect=PermissionError('busy')
        with patch.object(prepare.time,'sleep'),self.assertRaises(FileExistsError):
            prepare.publish_stage(stage,final)
        stage.rename.assert_called_once_with(final)

    def test_persistent_publish_lock_stops_with_staging_retained(self):
        from unittest.mock import Mock
        stage=Mock();final=Mock();final.exists.return_value=False
        stage.rename.side_effect=PermissionError('busy')
        with patch.object(prepare.time,'sleep'),self.assertRaises(PermissionError):
            prepare.publish_stage(stage,final)
        self.assertEqual(stage.rename.call_count,8)
        stage.unlink.assert_not_called()

    def test_unsafe_paths_cannot_escape_staging(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name in ('../outside', '/outside', 'C:/outside', 'a\\b', 'a/../b', 'a//b', './b', ''):
                with self.subTest(name=name), self.assertRaises(ValueError):
                    prepare.target(Path(tmp), name)

    def test_modified_kit_stops_before_any_preparation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/'prepare.py').write_bytes(b'changed')
            prepare.write_json(root/'KIT-SHA256.json', [row('prepare.py', b'original')])
            with patch.object(prepare, 'HERE', root), self.assertRaises(ValueError):
                prepare.verify_kit()

    def test_existing_prepared_output_is_never_replaced(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); existing = root/'Full'; existing.mkdir()
            (existing/'user-data').write_bytes(b'keep me')
            with patch.object(prepare, 'base_archive') as download, self.assertRaises(FileExistsError):
                prepare.prepare({'output_folder':'Full'}, root, root)
            download.assert_not_called()
            self.assertEqual((existing/'user-data').read_bytes(), b'keep me')

    def test_full_overlay_removes_academic_policy_and_preserves_shared_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with zipfile.ZipFile(root/'payload.zip', 'w') as z:
                z.writestr('shared.dll', b'unchanged binary')
                z.writestr('policy.json', b'academic')
                z.writestr('academic-only.json', b'restricted')
            overlay = io.BytesIO()
            with zipfile.ZipFile(overlay, 'w') as z: z.writestr('payload/policy.json', b'full')
            spec = dict(platform='Windows', payload_overlay=[row('policy.json', b'full')],
                        payload_remove=['academic-only.json'],
                        full_payload_inventory=sorted([row('shared.dll', b'unchanged binary'), row('policy.json', b'full')], key=lambda r:r['path']))
            with zipfile.ZipFile(overlay) as z: self.assertEqual(prepare.patch_payload(root, spec, z), 2)
            with zipfile.ZipFile(root/'payload.zip') as z:
                self.assertEqual(set(z.namelist()), {'shared.dll', 'policy.json'})
                self.assertEqual(z.read('shared.dll'), b'unchanged binary')
                self.assertEqual(z.read('policy.json'), b'full')

    def test_tampered_overlay_cannot_replace_original_payload(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with zipfile.ZipFile(root/'payload.zip', 'w') as z: z.writestr('policy.json', b'academic')
            before = (root/'payload.zip').read_bytes()
            overlay = io.BytesIO()
            with zipfile.ZipFile(overlay, 'w') as z: z.writestr('payload/policy.json', b'tampered')
            spec = dict(platform='Windows', payload_overlay=[row('policy.json', b'full')], payload_remove=[], full_payload_inventory=[])
            with zipfile.ZipFile(overlay) as z, self.assertRaises(ValueError): prepare.patch_payload(root, spec, z)
            self.assertEqual((root/'payload.zip').read_bytes(), before)

    def test_incomplete_full_result_is_rejected_before_replacement(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with zipfile.ZipFile(root/'payload.zip', 'w') as z: z.writestr('shared.dll', b'keep')
            before = (root/'payload.zip').read_bytes()
            overlay = io.BytesIO()
            with zipfile.ZipFile(overlay, 'w'): pass
            spec = dict(platform='Windows', payload_overlay=[], payload_remove=[], full_payload_inventory=[row('missing.py', b'expected')])
            with zipfile.ZipFile(overlay) as z, self.assertRaises(ValueError): prepare.patch_payload(root, spec, z)
            self.assertEqual((root/'payload.zip').read_bytes(), before)

    def test_unexpected_outer_file_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); archive = root/'bad.zip'; stage=root/'stage'; stage.mkdir()
            with zipfile.ZipFile(archive, 'w') as z: z.writestr('../escape', b'bad')
            with self.assertRaises(ValueError): prepare.unpack_outer(archive, {'platform':'Windows', 'base_outer':[]}, stage)
            self.assertFalse((root/'escape').exists())

    def test_repacked_mac_archive_pins_and_checksum_file_are_current(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/'payload.tar.gz').write_bytes(b'repacked payload')
            original_source = {'sha256': 'original-source-provenance'}
            prepare.write_json(root/'manifest.json', {
                'source_payload': original_source,
                'application': {'payload_bytes': 1, 'payload_sha256': 'old'},
                'artifacts': {'payload.tar.gz': {'bytes': 1, 'sha256': 'old'}},
            })
            prepare.finalize_unix_metadata(root, {'packaging_revision': 'test'})
            manifest = json.loads((root/'manifest.json').read_text())
            sha = prepare.digest(root/'payload.tar.gz')
            self.assertEqual(manifest['application']['payload_sha256'], sha)
            self.assertEqual(manifest['artifacts']['payload.tar.gz'], {'bytes': 16, 'sha256': sha})
            self.assertEqual(manifest['source_payload'], original_source)
            self.assertIn(prepare.digest(root/'manifest.json') + '  manifest.json', (root/'SHA256SUMS').read_text())

    def test_patch_and_trial_do_not_claim_original_baseline_parity(self):
        self.assertTrue(prepare.verification_fields({})['application_files_match_full_baseline'])
        for trial in (False, True):
            spec = {'source_patch': {'id': 'reviewed-patch'}}
            if trial: spec['trial_duration_hours'] = 72
            fields = prepare.verification_fields(spec)
            self.assertFalse(fields['application_files_match_full_baseline'])
            self.assertTrue(fields['matches_declared_inventory'])
            self.assertTrue(fields['matches_patched_inventory'])
            self.assertEqual(fields.get('matches_trial_inventory', False), trial)

    def test_linux_authoritative_component_pin_tracks_repacked_payload(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/'payload.tar.gz').write_bytes(b'patched payload')
            prepare.write_json(root/'manifest.json', {'components': {'payload.tar.gz': {'bytes': 1, 'sha256': 'old'}}})
            prepare.finalize_unix_metadata(root, {'packaging_revision': 'test', 'source_patch': {'id':'perf'}})
            manifest = json.loads((root/'manifest.json').read_text())
            self.assertEqual(manifest['components']['payload.tar.gz'], {'bytes':15, 'sha256':prepare.digest(root/'payload.tar.gz')})
            self.assertFalse(manifest['storefront_packaging']['application_files_match_full_baseline'])


if __name__ == '__main__': unittest.main()
