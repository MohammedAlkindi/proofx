PX-COL-004: successive-halving prefix screening versus single-stage odd count.
Protocol: docs/experiments/px-col-004-protocol.md. Python 3.13, NumPy only.

  python -m unittest -v test_study
  python study.py development --output DIR
  python study.py test --output DIR --freeze-commit <freeze SHA>
  python verify.py DIR            (and: python verify.py DIR --corrupt, which must FAIL)

From the repository root, python scripts/reproduce_collatz_note.py reruns the test
phase from scratch, compares it with test/, and runs the verifier (about 3 minutes).

development/ holds the frozen development run. The test run is added after the
freeze commit, together with its verification log and results.
