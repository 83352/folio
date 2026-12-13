import sys, time
from .db import db, get

with db() as c:
    age = time.time() - float(get(c, sys.argv[1] + "_beat", 0))
sys.exit(0 if age < (900 if sys.argv[1] == "worker" else 120) else 1)
