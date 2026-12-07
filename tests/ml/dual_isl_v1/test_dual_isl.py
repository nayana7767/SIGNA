import ast
from pathlib import Path
import sys
import threading
import time
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch
import numpy as np

ROOT = Path(__file__).resolve().parents[3] / 'ml' / 'isl_core'
sys.path.insert(0,str(ROOT))
from dual_isl_v1.core import Composer, HandSelector, SelectedHand, TemporalWindow, static_features, temporal_features
from dual_isl_v1.models import alphabet, decode_output, Prediction
from dual_isl_v1.worker import InferenceWorker, Request


def hand(offset=0.0):
    return [NS(x=.13+i*.004+offset, y=.37+i*.006, z=.002*i) for i in range(21)]


def result(sides):
    return NS(hand_landmarks=[h for side,h in sides], handedness=[[NS(category_name=side,score=.99)] for side,h in sides])


class PreprocessingTests(unittest.TestCase):
    def test_static_exact_against_reference(self):
        from dual_isl_v1.reference_runtime import normalize_hand_for_isl
        for value in [hand(),hand(.05)]:
            actual=static_features(value)
            np.testing.assert_array_equal(actual,normalize_hand_for_isl(value))
            self.assertEqual(actual.dtype,np.float32)
            self.assertEqual(actual.shape,(63,))
            self.assertEqual(float(np.max(np.abs(actual))),1)
            np.testing.assert_array_equal(actual[:3],np.zeros(3))

    def test_temporal_exact_reference_without_max_scaling(self):
        values=hand()
        c=np.array([[p.x,p.y,p.z] for p in values],dtype=np.float32)
        c-=c[0]
        np.testing.assert_array_equal(temporal_features(values),c.flatten())
        self.assertLess(np.abs(temporal_features(values)).max(),1)
        self.assertFalse(np.array_equal(static_features(values),temporal_features(values)))

    def test_invalid_hand_rejected(self):
        for values in [hand()[:20], [NS(x=float('nan'),y=0,z=0)]*21]:
            for fn in [static_features,temporal_features]:
                with self.assertRaises(ValueError):fn(values)

    def test_zero_hand_never_selected(self):
        selector=HandSelector()
        self.assertIsNone(selector.select(result([('Left',[NS(x=0,y=0,z=0)]*21)])))

    def test_mappings_keep_independent_order(self):
        labels=list('ABCDEFGHIJKLMNOPQRSTUVWXYZ')
        reverse=labels[::-1]
        probs=np.zeros((1,26));probs[0,0]=1
        self.assertEqual(decode_output(probs,alphabet(labels,'static')).letter,'A')
        self.assertEqual(decode_output(probs,alphabet(reverse,'lstm')).letter,'Z')
        with self.assertRaises(ValueError):alphabet(['A']*26,'bad')
        with self.assertRaises(ValueError):decode_output(np.ones((1,26)),labels)


class ContinuityTests(unittest.TestCase):
    def test_selected_hand_survives_list_reordering(self):
        selector=HandSelector('left')
        one=selector.select(result([('Left',hand()),('Right',hand(.5))]))
        two=selector.select(result([('Right',hand(.5)),('Left',hand(.01))]))
        self.assertEqual((one.side,two.side),('left','left'))
        self.assertEqual(one.track_id,two.track_id)
        self.assertEqual(two.index,1)

    def test_hand_change_and_loss_reset_identity(self):
        selector=HandSelector()
        first=selector.select(result([('Left',hand())]))
        self.assertIsNone(selector.select(result([('Right',hand())])))
        second=selector.select(result([('Right',hand())]))
        self.assertNotEqual(first.track_id,second.track_id)
        self.assertIsNone(selector.select(result([])))

    def test_temporal_shape_at_30_and_sliding(self):
        window=TemporalWindow()
        selected=SelectedHand(0,hand(),'left',1)
        for i in range(31):
            s,t=window.add(selected,1,i*.04,(480,640,3))
            self.assertEqual(s.shape,(1,63))
            if i<29:self.assertIsNone(t)
            else:
                self.assertEqual(t.shape,(1,30,63))
                self.assertEqual(t.dtype,np.float32)
        self.assertEqual(len(window.frames),30)

    def test_changes_reset_temporal_window(self):
        for change in ['hand','side','epoch','gap','shape']:
            window=TemporalWindow()
            one=SelectedHand(0,hand(),'left',1)
            for i in range(30):window.add(one,1,i*.04,(480,640,3))
            two=SelectedHand(0,hand(),'right' if change=='side' else 'left',2 if change=='hand' else 1)
            _,temporal=window.add(two,2 if change=='epoch' else 1,3 if change=='gap' else 1.2,
                                 (640,480,3) if change=='shape' else (480,640,3))
            self.assertIsNone(temporal)
            self.assertEqual(len(window.frames),1)


class ComposerTests(unittest.TestCase):
    def composer(self):return Composer(.8,3,.2,.3,.8)

    def hold(self,c,label,start=0):
        for i in range(12):c.update(label,.95,start+i*.1)

    def test_hold_commits_once(self):
        c=self.composer();self.hold(c,'A');self.hold(c,'A',2)
        self.assertEqual(c.text,'A')

    def test_release_allows_intentional_repeat(self):
        c=self.composer();self.hold(c,'A')
        c.presence(False,2);c.presence(False,2.4);c.presence(True,2.5)
        self.hold(c,'A',3)
        self.assertEqual(c.text,'AA')

    def test_confidence_dropout_does_not_rearm_repeat(self):
        c=self.composer();self.hold(c,'A')
        c.update('A',.1,2);self.hold(c,'A',3)
        self.assertEqual(c.text,'A')

    def test_explicit_confirmation_allows_repeat(self):
        c=self.composer();self.hold(c,'A')
        self.assertTrue(c.confirm(1.2));self.assertEqual(c.text,'AA')
        self.assertFalse(c.confirm(3))

    def test_time_and_distinct_updates_required(self):
        c=self.composer()
        for i in range(20):c.update('B',.9,.01)
        self.assertEqual(c.text,'')
        c.update('B',.9,.3);self.assertEqual(c.text,'B')

    def test_different_letters_commit_independently(self):
        c=self.composer();self.hold(c,'A');self.hold(c,'B',2);self.hold(c,'A',4)
        self.assertEqual(c.text,'ABA')

    def test_pause_and_manual_edit(self):
        c=self.composer();c.edit('replace','HELLO');c.edit('space');c.edit('replace',c.text+'X')
        c.edit('backspace');self.assertEqual(c.text,'HELLO ')
        c.edit('pause');self.hold(c,'Z');self.assertEqual(c.text,'HELLO ')
        c.edit('pause');self.hold(c,'Z',3);self.assertEqual(c.text,'HELLO Z')
        c.edit('clear');self.assertEqual(c.text,'')

    def test_unstable_or_low_confidence_no_commit(self):
        c=self.composer()
        for i in range(20):c.update('A' if i%2 else 'B',.99,i*.1)
        self.assertEqual(c.text,'')
        c.update('A',.4,3);self.assertIsNone(c.candidate)


class WorkerTests(unittest.TestCase):
    def test_inflight_result_invalidated_on_hand_loss(self):
        entered,release=threading.Event(),threading.Event()
        class Model:
            metadata={}
            def predict(self,*args):
                entered.set();release.wait(2)
                return Prediction('A',.99),Prediction('B',.99),1
        worker=InferenceWorker(Model,max_age=3).start()
        try:
            worker.invalidate(1)
            worker.offer(Request(1,1,time.monotonic(),np.zeros((1,63)),None))
            self.assertTrue(entered.wait(2))
            worker.invalidate(2);release.set()
            time.sleep(.05)
            self.assertIsNone(worker.poll())
        finally:release.set();worker.stop()

    def test_latest_request_overwrites_and_stale_result_is_rejected(self):
        gate=threading.Event()
        class Model:
            metadata={}
            def __init__(self):gate.wait(2)
            def predict(self,*args):return Prediction('A',.99),None,1
        worker=InferenceWorker(Model,max_age=1).start()
        try:
            for i in range(5):worker.offer(Request(0,i,time.monotonic(),np.zeros((1,63)),None))
            self.assertEqual(worker.dropped,4)
            gate.set()
            deadline=time.monotonic()+2
            output=None
            while output is None and time.monotonic()<deadline:
                time.sleep(.01);output=worker.poll()
            self.assertEqual(output.sequence,4)
            self.assertIsNone(worker.poll())
        finally:gate.set();worker.stop()


class RealModelTests(unittest.TestCase):
    def test_real_archives_classes_and_inference(self):
        from dual_isl_v1.models import DualModels
        models=DualModels(Path('C:/Users/asus/Downloads/ISL_Project'))
        self.assertEqual(models.static_labels,list('ABCDEFGHIJKLMNOPQRSTUVWXYZ'))
        self.assertEqual(models.lstm_labels,list('ABCDEFGHIJKLMNOPQRSTUVWXYZ'))
        static=static_features(hand()).reshape(1,63)
        temporal=np.repeat(temporal_features(hand())[None,None,:],30,axis=1)
        a,b,elapsed=models.predict(static,temporal)
        self.assertIn(a.letter,models.static_labels);self.assertIn(b.letter,models.lstm_labels)
        self.assertGreaterEqual(a.confidence,0);self.assertLessEqual(b.confidence,1)
        with self.assertRaises(ValueError):models.predict(np.zeros((1,30,63),np.float32))
        with self.assertRaises(ValueError):models.predict(static,np.zeros((1,29,63),np.float32))


class SessionTests(unittest.TestCase):
    def test_gui_redraw_preserves_pending_manual_edit(self):
        from dual_isl_v1.application import Window
        class Text:
            def __init__(self):self.value='USER CORRECTION';self.modified=True
            def get(self,*args):return self.value
            def edit_modified(self,value=None):
                if value is None:return self.modified
                self.modified=value
            def delete(self,*args):self.value=''
            def insert(self,index,value):self.value=value
        widget=Window.__new__(Window)
        composer=Composer()
        def edit(action,value):composer.edit(action,value)
        widget.session=NS(composer=composer,edit=edit)
        widget.syncing=False;widget.text=Text()
        widget.sync_text()
        self.assertEqual(widget.text.value,'USER CORRECTION')
        self.assertEqual(composer.text,'USER CORRECTION')
        self.assertTrue(composer.paused)

    def test_age_gate_live_dual_requests_loss_and_pause(self):
        from dual_isl_v1 import application as app
        from dfr1154_camera import FramePacket
        class FakeAge:
            def __init__(self,cfg):
                self.locked=False;self.ready=True
            def poll(self):pass
            def submit(self,*args):pass
        class FakeWorker:
            error=None
            def __init__(self,*args):self.offers=[];self.invalidations=[]
            def invalidate(self,generation):self.invalidations.append(generation)
            def offer(self,request):self.offers.append(request)
            def poll(self):return None
        args=app.parse_args(['--no-age'])
        clock=[100.]
        with patch.object(app,'AgeController',FakeAge),patch.object(app,'InferenceWorker',FakeWorker), \
             patch.object(app.time,'monotonic',lambda:clock[0]):
            session=app.Session(args)
            current=[result([('Left',hand())])]
            session.tracker=NS(detect=lambda *args:(current[0],None))
            def packet():
                return FramePacket(np.zeros((480,640,3),np.uint8),session.sequence+1,1,clock[0],clock[0])
            session.camera=NS(read=lambda *args,**kwargs:packet())
            session.log_metrics=lambda:None
            session.tick()
            self.assertEqual(session.worker.offers,[])
            session.age.locked=True
            for i in range(30):
                clock[0]+=.04;session.tick()
            self.assertEqual(session.worker.offers[-1].static.shape,(1,63))
            self.assertEqual(session.worker.offers[-1].temporal.shape,(1,30,63))
            generation=session.window.generation
            current[0]=result([]);clock[0]+=.04;session.tick()
            self.assertEqual(len(session.window.frames),0)
            self.assertGreater(session.window.generation,generation)
            self.assertIsNone(session.static);self.assertIsNone(session.temporal)
            current[0]=result([('Left',hand())]);clock[0]+=.04;session.tick()
            self.assertIsNone(session.worker.offers[-1].temporal)
            session.edit('pause')
            count=len(session.worker.offers)
            clock[0]+=.04;session.tick()
            self.assertEqual(len(session.worker.offers),count)
            self.assertEqual(len(session.window.frames),0)

    def test_unchanged_working_reference(self):
        import hashlib,json
        manifest=json.loads((ROOT/'dual_isl_v1/reference_manifest.json').read_text())
        copied=(ROOT/'dual_isl_v1/reference_runtime.py').read_bytes()
        self.assertEqual(hashlib.sha256(copied).hexdigest(),manifest['sha256'])
        self.assertEqual(copied,Path(manifest['source']).read_bytes())


if __name__=='__main__':unittest.main()
