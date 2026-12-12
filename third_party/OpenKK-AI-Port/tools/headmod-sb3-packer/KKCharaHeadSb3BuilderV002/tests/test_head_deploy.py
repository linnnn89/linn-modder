import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import head_deploy as deploy

class AccessDenied(Exception): pass
class NoSuchProcess(Exception): pass

class DeploymentTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name); self.game=self.root/'game'; self.target=self.game/'mods/openkk/head/test.zipmod'
        self.source=self.root/'source.zipmod'; self.source.write_bytes(b'validated head package')
        self.sha=deploy.sha256_file(self.source)

    def gate(self, rows, kernels=None, blocked=()):
        fake=types.SimpleNamespace(AccessDenied=AccessDenied,NoSuchProcess=NoSuchProcess,
            process_iter=lambda attrs:iter(types.SimpleNamespace(info=r) for r in rows))
        with patch.dict(sys.modules,psutil=fake), patch.object(deploy,'windows_kernel_identities',return_value=kernels or {}):
            return deploy.process_gate(self.game,blocked)

    def test_kernel_identities_require_native_parent_session_and_no_image(self):
        good=[{'ProcessId':0,'ParentProcessId':0,'SessionId':0,'Name':'System Idle Process','ExecutablePath':None},
              {'ProcessId':4,'ParentProcessId':0,'SessionId':0,'Name':'System','ExecutablePath':None},
              {'ProcessId':236,'ParentProcessId':4,'SessionId':0,'Name':'Secure System','ExecutablePath':None}]
        self.assertEqual({0:'System Idle Process',4:'System',236:'Secure System'},deploy.kernel_identities(good))
        for delta in [{'ParentProcessId':77},{'SessionId':1},{'ExecutablePath':'C:/x.exe'},{'Name':'unknown.exe'}]:
            self.assertEqual({},deploy.kernel_identities([{**good[2],**delta}]))

    def test_corroborated_kernel_entries_only(self):
        self.assertEqual([],self.gate([{'pid':236,'name':'','exe':''}],{236:'Secure System'}))
        for row in [{'pid':237,'name':'','exe':''},{'pid':236,'name':'Koikatu.exe','exe':''}]:
            with self.assertRaisesRegex(RuntimeError,'unknown; gate is closed'):
                self.gate([row],{236:'Secure System'})

    def test_unknown_user_process_remains_closed(self):
        for name,exe in [(None,'C:/safe.exe'),('safe.exe',None)]:
            with self.assertRaisesRegex(RuntimeError,'unknown; gate is closed'):
                self.gate([{'pid':80,'name':name,'exe':exe}])

    def test_blocked_and_game_root_processes_detected(self):
        rows=[{'pid':10,'name':'Koikatu.EXE','exe':str(self.root/'Koikatu.exe')},
              {'pid':11,'name':'helper.exe','exe':str(self.game/'helper.exe')}]
        self.assertEqual([10,11],[r['pid'] for r in self.gate(rows,blocked=['koikatu.exe'])])
        self.assertEqual(236,self.gate([{'pid':236,'name':'','exe':''}],{236:'Secure System'},['secure system'])[0]['pid'])

    def test_native_failure_is_not_empty_success(self):
        with patch.object(deploy.sys,'platform','win32'),patch.object(deploy.subprocess,'run',side_effect=OSError('query failed')):
            with self.assertRaisesRegex(RuntimeError,'gate is closed'):
                deploy.windows_kernel_identities()

    def test_unknown_access_is_not_ignored(self):
        def bad(attrs): raise AccessDenied()
        fake=types.SimpleNamespace(AccessDenied=AccessDenied,NoSuchProcess=NoSuchProcess,process_iter=bad)
        with patch.dict(sys.modules,psutil=fake),self.assertRaisesRegex(RuntimeError,'inaccessible; gate is closed'):
            deploy.process_gate(self.game)

    def test_publication_preserves_source_and_checks_twice(self):
        with patch.object(deploy,'process_gate',return_value=[]) as gate:
            deploy.publish_new(self.source,self.target,self.game,self.sha)
        self.assertEqual(2,gate.call_count)
        self.assertEqual(self.source.read_bytes(),self.target.read_bytes())

    def test_changed_source_and_foreign_target_rejected(self):
        with patch.object(deploy,'process_gate',return_value=[]):
            with self.assertRaisesRegex(RuntimeError,'differs'):
                deploy.publish_new(self.source,self.target,self.game,'0'*64)
            self.target.parent.mkdir(parents=True); self.target.write_bytes(b'foreign')
            with self.assertRaises(FileExistsError):
                deploy.publish_new(self.source,self.target,self.game,self.sha)
        self.assertEqual(b'foreign',self.target.read_bytes())

    def test_second_gate_blocks_publication_and_cleans_staging(self):
        with patch.object(deploy,'process_gate',side_effect=[[],[{'pid':100,'name':'Koikatu.exe'}]]):
            with self.assertRaisesRegex(RuntimeError,'started before publication'):
                deploy.publish_new(self.source,self.target,self.game,self.sha)
        self.assertFalse(self.target.exists())
        self.assertEqual([],list(self.target.parent.glob('*.deploying-*')))

    def test_escape_target_rejected(self):
        with self.assertRaisesRegex(ValueError,'gameRoot/mods/openkk'):
            deploy.publish_new(self.source,self.root/'outside.zipmod',self.game,self.sha)

if __name__=='__main__': unittest.main()
