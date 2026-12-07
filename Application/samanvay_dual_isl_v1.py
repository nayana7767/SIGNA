"""Separate Samanvay dual-recognition entry point; working scripts stay intact."""
import multiprocessing
from dual_isl_v1.application import main

if __name__ == '__main__':
    multiprocessing.freeze_support()
    raise SystemExit(main())
