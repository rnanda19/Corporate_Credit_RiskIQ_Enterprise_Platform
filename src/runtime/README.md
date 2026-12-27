# src/runtime

Copied from BankHealth_IQ_K1/src/k1/runtime (owner's own files, unchanged).

Use at the top of every notebook:
```python
import sys; sys.path.insert(0, str(PROJECT_ROOT / "src" / "runtime"))
import nb_runtime
rt = nb_runtime.start(monitor=True)   # thread cap 92%, RAM cap 92%, launches temperature monitor
...
rt.tick("after stage X")              # 20 s hold only after 10 min AND a sensor >= 50 C
rt.check_ram()                        # waits if RAM >= 92%
print(rt.summary())
```
