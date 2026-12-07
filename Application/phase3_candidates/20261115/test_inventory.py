import hashlib,json,sys,unittest
from pathlib import Path
HERE=Path(__file__).resolve().parent
APP=HERE.parent.parent
sys.path.insert(0,str(APP))
from dual_isl_v1.pilot import FEATURES, PilotModel
from dual_isl_v1.word_runtime import WINDOW_FRAMES, FRAME_FEATURES
class CandidateInventoryTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.mapping=json.loads((HERE/'vocabulary.json').read_text(encoding='utf8'))
  cls.video=json.loads((HERE/'video_inventory.json').read_text(encoding='utf8'))
  cls.land=json.loads((HERE/'landmark_inventory.json').read_text(encoding='utf8'))
  cls.audit=json.loads((HERE/'landmark_format_audit.json').read_text(encoding='utf8'))
 def test_target_has_exactly_100_unique_labels(self):
  labels=[r['gloss'] for r in self.mapping['labels']]
  self.assertEqual(len(labels),100);self.assertEqual(len(set(labels)),100)
 def test_availability_is_evidence_based(self):
  available=[r for r in self.mapping['labels'] if r['availability']=='available']
  missing=[r for r in self.mapping['labels'] if r['availability']=='unavailable']
  self.assertEqual(len(available),42);self.assertEqual(len(missing),58)
  self.assertTrue(all(r['video_clips']==15 and r['landmark_signers']==15 for r in available))
 def test_h5_metadata_and_downloaded_files(self):
  self.assertEqual(self.audit['files_expected'],630);self.assertEqual(self.audit['files_valid'],630);self.assertEqual(self.audit['issues'],[])
  self.assertTrue(all(tuple(map(int,s.strip('()').split(', ')))[1:]==(2,21,3) for s in self.audit['tensor_shapes']))
  manifest=[c for row in self.land['rows'] for c in row['landmark_paths']]
  self.assertEqual(len(manifest),630)
  for row in manifest:
   path=HERE/'data'/'landmarks'/row['signer']/Path(row['path']).name
   self.assertEqual(path.stat().st_size,row['size'])
   self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),row['oid'])
 def test_signer_independent_candidate_split_counts(self):
  split=self.mapping['signer_split']; sets={k:set(v) for k,v in split.items()}
  self.assertFalse(sets['train']&sets['validation']);self.assertFalse(sets['train']&sets['test']);self.assertFalse(sets['validation']&sets['test'])
  self.assertEqual([len(sets[k])*42 for k in ('train','validation','test')],[420,84,126])
 def test_actual_model_input_contracts_are_recorded(self):
  self.assertEqual(FEATURES,2376)
  self.assertEqual((WINDOW_FRAMES,FRAME_FEATURES),(30,128))
  model=PilotModel(APP/'phase3_candidates'/'20261114'/'expanded_pilot_model.npz')
  self.assertEqual(len(model.labels),19)
  self.assertEqual(model.mean.shape,(2376,))
 def test_existing_baseline_file_is_still_the_active_19_class_model(self):
  settings=json.loads((APP/'web_app'/'settings.json').read_text(encoding='utf8'))
  metrics=json.loads((APP/'phase3_candidates'/'20261114'/'metrics.json').read_text(encoding='utf8'))
  active=APP/settings['model_path'];candidate=APP/'phase3_candidates'/'20261114'/'expanded_pilot_model.npz'
  self.assertEqual(len(settings['model_labels']),19)
  self.assertEqual(hashlib.sha256(active.read_bytes()).hexdigest(),metrics['model_sha256'])
  self.assertEqual(hashlib.sha256(active.read_bytes()).hexdigest(),hashlib.sha256(candidate.read_bytes()).hexdigest())
  self.assertFalse((HERE/'100_class_model.npz').exists())
if __name__=='__main__':unittest.main(verbosity=2)


