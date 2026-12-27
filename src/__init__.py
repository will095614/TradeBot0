"""TradeBot0 core package."""
import os

# numpy ships OpenBLAS, which reserves about 32 MB per CPU core on import (640 MB
# on a 20-core PC). TradeBot0 does no linear algebra, so one thread is enough.
# This must run before the first numpy import, hence here.
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
