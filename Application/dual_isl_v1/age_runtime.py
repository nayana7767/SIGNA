"""Working age controller, with checkpoint-loader compatibility scoped to its child."""
import multiprocessing
import os
from . import reference_runtime as reference


def trusted_age_process(cfg, inbox, outbox):
    # The reference YOLO version omits weights_only when loading the user's
    # existing trusted person/face checkpoint. PyTorch >=2.6 changed the default.
    # Scope the documented compatibility switch to this expendable age process;
    # no global torch.load monkeypatch and no changes to the checkpoint.
    os.environ['TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD'] = '1'
    reference.age_process(cfg, inbox, outbox)


class AgeController(reference.AgeController):
    def start(self):
        if not self.cfg.age_enabled:
            self.locked = True
            return
        self.process = multiprocessing.get_context('spawn').Process(
            target=trusted_age_process, args=(self.cfg,self.inbox,self.outbox),
            daemon=True,name='samanvay-age-estimator')
        self.process.start()
